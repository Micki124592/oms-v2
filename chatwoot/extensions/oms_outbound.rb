# State machine used both by the web application and the local outbound runner.
require 'digest'
require 'json'
require 'base64'

module OmsOutbound
  CONFIG_NAME = 'OMS_OUTBOUND_V1'.freeze
  SUPPORTED = %w[allegro empik mediaexpert].freeze
  BLOCKED = {
    'aliexpress' => 'AliExpress: brak uprawnień czatu IM. Spór/zwrot wymaga osobnej akcji w panelu; odpowiedź tekstowa nie zmienia kwoty ani rozwiązania sporu.',
    'emag' => 'eMAG: kanał zgłoszeń i uwag do zamówień. Odpowiedz w panelu eMAG — API czatu nie jest podłączone.',
    'erli' => 'Erli: kanał komentarzy i zwrotów. Odpowiedz w panelu Erli — API czatu nie jest podłączone.',
    'vonhalsky' => 'InPost von Halsky: kanał zgłoszeń. Odpowiedz w panelu marketplace — API czatu nie jest podłączone.'
  }.freeze

  def self.config
    InstallationConfig.find_by(name: CONFIG_NAME)&.value || {}
  end

  def self.state(message)
    message.additional_attributes.fetch('oms_outbound', {})
  end

  def self.thread_lock(conversation)
    key = conversation.additional_attributes.fetch('oms_thread_key')
    lock_id = Digest::SHA256.hexdigest(key)[0, 15].to_i(16)
    ActiveRecord::Base.connection.execute("SELECT pg_advisory_xact_lock(#{lock_id})")
  end

  def self.fingerprint(message)
    Digest::SHA256.hexdigest(JSON.generate([message.content, message.private, message.message_type,
      message.sender_type, message.source_id, message.attachments.order(:id).map { |a| [a.id, a.file.blob_id, a.file.blob.checksum] }]))
  end

  def self.write_state(message, state, error = nil, status = nil)
    attrs = message.additional_attributes.merge('oms_outbound' => state)
    content_attrs = (message.content_attributes || {}).merge('external_error' => error)
    changes = {additional_attributes: attrs, content_attributes: content_attrs, updated_at: Time.current}
    changes[:status] = Message.statuses.fetch(status) if status
    message.update_columns(changes)
  end

  def self.broadcast(message)
    event = Struct.new(:data).new({message: message.reload, previous_changes: {}})
    ActionCableListener.instance.message_updated(event)
  end

  def self.eligible?(message)
    message.outgoing? && !message.private? && message.sender_type == 'User' &&
      !message.additional_attributes['oms_imported'] && !message.additional_attributes['oms_outbound_sent'] &&
      message.source_id.blank? && message.conversation.additional_attributes['oms_thread_key'].present?
  end

  def self.validate_mapping!(message, cfg)
    conv = message.conversation
    attrs = conv.additional_attributes
    source, alias_name = attrs.values_at('oms_source', 'oms_source_account')
    expected = cfg.fetch('inboxes', {})["#{source}:#{alias_name}"]
    raise 'Nieprawidłowe mapowanie konta marketplace.' unless expected.to_i == conv.inbox_id && expected.present?
    raise 'Niezgodny klucz wątku.' unless attrs['oms_thread_key'] == "oms:#{source}:#{alias_name}:#{attrs['oms_thread_id']}"
    raise BLOCKED.fetch(source, 'Ten kanał nie obsługuje zwykłych odpowiedzi.') unless SUPPORTED.include?(source)
    raise 'Kanał nie jest kanałem API.' unless conv.inbox.channel_type == 'Channel::Api'
    raise 'Kanał ma drugi mechanizm wysyłki (webhook).' if conv.inbox.channel.webhook_url.present?
  end

  def self.queue(message)
    return unless eligible?(message)
    cfg = config
    source = message.conversation.additional_attributes['oms_source']
    error = BLOCKED[source]
    error ||= 'Moduł odpowiedzi nie jest aktywny dla tego konta. Wiadomość pozostała lokalnie.' unless cfg['enabled'] && cfg['account_id'] == message.account_id
    if error
      message.additional_attributes = message.additional_attributes.merge('oms_outbound' => {'state' => 'blocked', 'error' => error})
      message.content_attributes = (message.content_attributes || {}).merge('external_error' => error)
      message.status = :failed
    else
      message.additional_attributes = message.additional_attributes.merge('oms_outbound' => {'state' => 'queued', 'queued_at' => Time.current.iso8601})
    end
  end
end

module OmsOutboundMessageHooks
  def execute_after_create_commit_callbacks
    if outgoing? && !private? && !additional_attributes['oms_imported'] &&
       conversation.additional_attributes['oms_thread_key'].present?
      # A locally queued or blocked reply is not a response delivered to the
      # marketplace. Do not clear waiting/SLA or invoke outgoing automation yet.
      set_conversation_activity
      ActionCableListener.instance.message_created(Struct.new(:data).new({message: self}))
      return
    end
    super
  end

  def send_reply
    # OMS runner owns sending; never also send API-channel continuity email.
    return if conversation.additional_attributes['oms_thread_key'].present?
    super
  end
end

Rails.application.config.to_prepare do
  unless Message < OmsOutboundMessageHooks
    Message.prepend(OmsOutboundMessageHooks)
    Message.before_create { OmsOutbound.queue(self) }
  end
end
