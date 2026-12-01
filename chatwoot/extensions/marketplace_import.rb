# Called only by the local OMS worker, not exposed as an HTTP endpoint.
require 'json'
require 'digest'
require 'base64'
require 'ostruct'
require 'stringio'

# Import must never replay history through email, webhook, bots or automation.
# These overrides exist only in this short-lived Rails runner process.
module OmsImportCallbacks
  def execute_after_create_commit_callbacks
    return if additional_attributes['oms_imported']
    super
  end
end
Message.prepend(OmsImportCallbacks)

payload = JSON.parse(STDIN.read)
account = Account.find(Integer(payload.fetch('account_id')))
raise 'Automatic rules must be reviewed before import' if account.automation_rules.exists?
user = account.users.find_by!(email: 'bok@onoplus.pl')
summary = {threads_created: 0, messages_created: 0, messages_existing: 0, attachments_created: 0, threads: 0}
payload.fetch('threads').each do |thread|
  inbox = account.inboxes.find(Integer(thread.fetch('inbox_id')))
  raise 'Import supports API inbox only' unless inbox.channel_type == 'Channel::Api'
  raise 'Inbox has webhook; review before importing history' if inbox.channel.webhook_url.present?
  key = thread.fetch('key')
  raise 'Invalid source key' unless key.start_with?('oms:') && key.length <= 500
  additions = []
  conversation = nil
  created = false
  ActiveRecord::Base.transaction do
    lock_id = Digest::SHA256.hexdigest(key)[0, 15].to_i(16)
    ActiveRecord::Base.connection.execute("SELECT pg_advisory_xact_lock(#{lock_id})")
    matches = account.conversations.where(inbox: inbox).where('additional_attributes ->> ? = ?', 'oms_thread_key', key)
    raise 'Duplicate thread mapping' if matches.count > 1
    conversation = matches.first
    created = conversation.nil?
    if created
      contact = account.contacts.find_or_create_by!(identifier: thread.fetch('contact_key')) do |record|
        record.name = thread.fetch('contact_name').presence || 'Klient marketplace'
      end
      ci = ContactInbox.find_or_create_by!(inbox: inbox, contact: contact) { |record| record.source_id = thread.fetch('contact_key') }
      conversation = account.conversations.create!(inbox: inbox, contact: contact, contact_inbox: ci,
        status: thread['closed'] ? :resolved : :open,
        additional_attributes: {'oms_thread_key' => key, 'oms_source' => thread.fetch('source'),
          'oms_source_account' => thread.fetch('source_account'), 'oms_thread_id' => thread.fetch('id'),
          'mail_subject' => thread['subject'], 'oms_entities' => thread['entities'] || [],
          'oms_sync_direction' => defined?(OmsOutbound) && OmsOutbound.config['enabled'] && OmsOutbound::SUPPORTED.include?(thread.fetch('source')) ? 'bidirectional' : 'incoming_only'})
      summary[:threads_created] += 1
    end
    thread.fetch('messages').sort_by { |message| [message.fetch('at'), message.fetch('id')] }.each do |record|
      source_id = key + ':' + record.fetch('id')
      if conversation.messages.exists?(source_id: source_id)
        summary[:messages_existing] += 1
        next
      end
      # An outbound reply may already exist remotely while its confirmation is
      # still being saved. Wait for that mapping instead of importing an echo.
      # Incoming messages continue to sync; unknown writes need reconciliation.
      if record['direction'] == 'outgoing' && conversation.messages.where(
          "additional_attributes #>> '{oms_outbound,state}' IN ('preparing','sending','uncertain')").exists?
        next
      end
      raise 'Invalid message direction' unless %w[incoming outgoing].include?(record.fetch('direction'))
      at = Time.iso8601(record.fetch('at'))
      message = conversation.messages.new(account: account, inbox: inbox, source_id: source_id,
        sender: record['direction'] == 'incoming' ? conversation.contact : user,
        message_type: record.fetch('direction'), content: record.fetch('content'),
        status: :delivered, created_at: at, updated_at: at,
        additional_attributes: {'oms_imported' => true, 'oms_source_sender' => record['sender'],
          'oms_original_message_id' => record.fetch('id')})
      record.fetch('attachments', []).each do |attachment|
        bytes = Base64.strict_decode64(attachment.fetch('data'))
        raise 'Attachment exceeds local limit' if bytes.bytesize > 20 * 1024 * 1024
        item = message.attachments.build(account_id: account.id, file_type: attachment.fetch('type', 'file'))
        item.file.attach(io: StringIO.new(bytes), filename: File.basename(attachment.fetch('name')),
                         content_type: attachment.fetch('mime', 'application/octet-stream'))
        summary[:attachments_created] += 1
      end
      message.save!
      additions << message
      summary[:messages_created] += 1
    end
    if additions.any?
      latest = conversation.messages.maximum(:created_at)
      first = conversation.messages.minimum(:created_at)
      attributes = {last_activity_at: latest, updated_at: Time.current}
      if created
        attributes[:created_at] = first
        # Keep source read state where supplied. Mirakl has no read state: its
        # historical messages form the initial local baseline, not fake unread.
        attributes[:agent_last_seen_at] = thread['unread'] == true ? nil : latest + 0.001.seconds
      elsif additions.any?(&:incoming?) && conversation.resolved?
        attributes[:status] = Conversation.statuses.fetch('open')
      end
      conversation.update_columns(attributes)
      conversation.contact.update_columns(last_activity_at: latest)
    end
  end
  summary[:threads] += 1
  if additions.any?
    conversation.reload
    # UI-only broadcasts: no global message dispatcher or outbound jobs.
    listener = ActionCableListener.instance
    event = OpenStruct.new(data: {conversation: conversation})
    created ? listener.conversation_created(event) : listener.conversation_updated(event)
    additions.each { |message| listener.message_created(OpenStruct.new(data: {message: message})) }
    Conversations::UnreadCounts::FilteredCountInvalidator.new(account).conversation_changed!
  end
end
puts 'OMS_IMPORT_RESULT:' + summary.to_json
