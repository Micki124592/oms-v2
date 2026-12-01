require 'json'
require 'securerandom'

input = JSON.parse(STDIN.read)
account = Account.find(Integer(input.fetch('account_id', 1)))
action = input.fetch('action')
result = {}

if action == 'configure'
  config = InstallationConfig.find_or_initialize_by(name: OmsOutbound::CONFIG_NAME)
  previous = config.value || {}
  enable = input.fetch('enabled', false) == true
  value = {'enabled' => enable, 'account_id' => account.id,
           'enabled_at' => enable && !previous['enabled'] ? Time.current.iso8601 : (previous['enabled_at'] || Time.current.iso8601),
           'inboxes' => input.fetch('inboxes')}
  config.value = value
  config.save!
  account.conversations.where("additional_attributes ? 'oms_thread_key'").find_each do |conversation|
    source = conversation.additional_attributes['oms_source']
    capable = enable && OmsOutbound::SUPPORTED.include?(source)
    conversation.update_columns(additional_attributes: conversation.additional_attributes.merge(
      'oms_sync_direction' => capable ? 'bidirectional' : 'incoming_only',
      'oms_reply_capability' => OmsOutbound::SUPPORTED.include?(source) ? 'chat' : 'seller_panel'))
  end
  result = value
elsif action == 'status'
  config = OmsOutbound.config
  messages = account.messages.reorder(nil).where("additional_attributes ? 'oms_outbound'")
  result = {config: config, counts: messages.group(Arel.sql("additional_attributes #>> '{oms_outbound,state}'")).count}
elsif action == 'claim'
  cfg = OmsOutbound.config
  jobs = []
  if cfg['enabled'] && cfg['account_id'] == account.id
    cutoff = Time.iso8601(cfg.fetch('enabled_at'))
    candidates = account.messages.joins(:conversation).reorder(:id).where(message_type: :outgoing, private: false, sender_type: 'User')
      .where("conversations.additional_attributes ? 'oms_thread_key'")
      .where('messages.created_at >= ?', cutoff).where(source_id: [nil, ''])
      .where("COALESCE(messages.additional_attributes ->> 'oms_imported','false') <> 'true'")
      .where("COALESCE(messages.additional_attributes ->> 'oms_outbound_sent','false') <> 'true'")
      .where("COALESCE(messages.additional_attributes #>> '{oms_outbound,state}', 'queued') = 'queued'")
      .limit(10)
    candidates.each do |candidate|
      # Skip unrelated native Chatwoot conversations.
      next unless candidate.conversation.additional_attributes['oms_thread_key'].present?
      ActiveRecord::Base.transaction do
        OmsOutbound.thread_lock(candidate.conversation)
        message = Message.lock.find(candidate.id)
        next unless OmsOutbound.eligible?(message) && %w[queued].include?(OmsOutbound.state(message).fetch('state', 'queued'))
        others = message.conversation.messages.where.not(id: message.id)
        next if others.where("additional_attributes #>> '{oms_outbound,state}' IN ('preparing','sending')").exists?
        begin
          if others.where("additional_attributes #>> '{oms_outbound,state}' = 'uncertain'").exists?
            raise 'Poprzednia odpowiedź w tym wątku ma niepewny wynik. Najpierw sprawdź panel marketplace i uzgodnij poprzednią wysyłkę.'
          end
          OmsOutbound.validate_mapping!(message, cfg)
          files = message.attachments.order(:id).map do |attachment|
            blob = attachment.file.blob
            raise 'Załącznik przekracza lokalny limit 20 MB.' if blob.byte_size > 20 * 1024 * 1024
            bytes = attachment.file.download
            {name: blob.filename.to_s, mime: blob.content_type, data: Base64.strict_encode64(bytes), sha256: Digest::SHA256.hexdigest(bytes)}
          end
          raise 'Za duże załączniki: limit 10 plików i 40 MB łącznie.' if files.length > 10 || message.attachments.sum { |a| a.file.blob.byte_size } > 40 * 1024 * 1024
          state = {'state' => 'preparing', 'claim_token' => SecureRandom.hex(16), 'claimed_at' => Time.current.iso8601,
                   'fingerprint' => OmsOutbound.fingerprint(message)}
          OmsOutbound.write_state(message, state)
          attrs = message.conversation.additional_attributes
          jobs << {id: message.id, claim_token: state['claim_token'], fingerprint: state['fingerprint'],
            conversation_id: message.conversation.display_id, inbox_id: message.inbox_id,
            source: attrs['oms_source'], source_account: attrs['oms_source_account'],
            thread_id: attrs['oms_thread_id'], thread_key: attrs['oms_thread_key'],
            sender_type: message.sender_type, private: message.private, imported: false,
            content: message.content, attachments: files}
        rescue StandardError => error
          OmsOutbound.write_state(message, {'state' => 'blocked', 'error' => error.message}, error.message, 'failed')
          OmsOutbound.broadcast(message)
        end
      end
    end
  end
  result = {jobs: jobs}
elsif %w[attempt settle].include?(action)
  message = account.messages.find(Integer(input.fetch('message_id')))
  ActiveRecord::Base.transaction do
    OmsOutbound.thread_lock(message.conversation)
    message.lock!
    state = OmsOutbound.state(message)
    raise 'Nieprawidłowy token operacji.' unless state['claim_token'] == input.fetch('claim_token')
    if action == 'attempt'
      raise 'Nieprawidłowy stan wysyłki.' unless state['state'] == 'preparing'
      raise 'Moduł odpowiedzi został wyłączony.' unless OmsOutbound.config['enabled']
      OmsOutbound.validate_mapping!(message, OmsOutbound.config)
      raise 'Treść lub pliki zmieniły się po pobraniu wiadomości.' unless OmsOutbound.eligible?(message) && OmsOutbound.fingerprint(message) == state['fingerprint']
      OmsOutbound.write_state(message, state.merge('state' => 'sending', 'attempted_at' => Time.current.iso8601))
      result = {allowed: true}
    else
      outcome = input.fetch('outcome')
      raise 'Nieprawidłowy wynik.' unless %w[accepted failed uncertain].include?(outcome)
      if state['state'] == 'accepted'
        result = {already_settled: true}
      else
        raise 'Nieprawidłowy stan rozliczenia.' unless %w[preparing sending uncertain].include?(state['state'])
        if outcome == 'accepted'
          raise 'Brak próby wysyłki.' unless %w[sending uncertain].include?(state['state'])
          remote_id = input.fetch('remote_id')
          raise 'Nieprawidłowy identyfikator potwierdzenia.' unless remote_id.is_a?(String) && remote_id.match?(/\A[A-Za-z0-9_-]{1,200}\z/)
          source_id = message.conversation.additional_attributes.fetch('oms_thread_key') + ':' + remote_id
          raise 'Odpowiedź już zaimportowana — wymaga uzgodnienia.' if message.conversation.messages.where(source_id: source_id).where.not(id: message.id).exists?
          message.update_columns(source_id: source_id,
            additional_attributes: message.additional_attributes.merge('oms_outbound_sent' => true), updated_at: Time.current)
          OmsOutbound.write_state(message, state.merge('state' => 'accepted', 'remote_id' => remote_id,
            'accepted_at' => Time.current.iso8601, 'remote_status' => input['remote_status']), nil, 'sent')
          conversation_changes = {status: Conversation.statuses.fetch('open'),
            assignee_id: message.sender_id, last_activity_at: message.created_at, waiting_since: nil}
          conversation_changes[:first_reply_created_at] = Time.current if message.conversation.first_reply_created_at.nil?
          message.conversation.update_columns(conversation_changes)
        else
          error = input.fetch('error', 'Nie udało się wysłać wiadomości.').to_s[0, 1000]
          OmsOutbound.write_state(message, state.merge('state' => outcome, 'error' => error, 'finished_at' => Time.current.iso8601), error, 'failed')
        end
        result = {settled: true, outcome: outcome}
      end
    end
  end
  OmsOutbound.broadcast(message) if action == 'settle'
  if action == 'settle' && result[:outcome] == 'accepted'
    ActionCableListener.instance.conversation_updated(Struct.new(:data).new({conversation: message.conversation.reload}))
  end
elsif action == 'recover'
  recovered = 0
  account.messages.where("additional_attributes #>> '{oms_outbound,state}' IN ('preparing','sending')").find_each do |message|
    state = OmsOutbound.state(message)
    at = Time.iso8601(state.fetch('attempted_at', state.fetch('claimed_at')))
    next if at > 15.minutes.ago
    ActiveRecord::Base.transaction do
      OmsOutbound.thread_lock(message.conversation)
      message.lock!
      state = OmsOutbound.state(message)
      next unless %w[preparing sending].include?(state['state'])
      error = state['state'] == 'sending' ? 'Przerwano proces podczas wysyłki. Wynik niepewny — sprawdź panel marketplace. Nie ponowiono wysyłki.' : 'Przerwano przygotowanie. Nic nie wysłano. Przygotuj nową odpowiedź.'
      outcome = state['state'] == 'sending' ? 'uncertain' : 'failed'
      OmsOutbound.write_state(message, state.merge('state' => outcome, 'error' => error), error, 'failed')
    end
    OmsOutbound.broadcast(message)
    recovered += 1
  end
  result = {recovered: recovered}
else
  raise 'Nieobsługiwana operacja.'
end
puts 'OMS_OUTBOUND_RESULT:' + result.to_json
