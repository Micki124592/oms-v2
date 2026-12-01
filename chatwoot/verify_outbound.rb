# Transactional integration audit. No network sends; all records rolled back.
require 'json'
require 'stringio'
account = Account.find(1)
user = account.users.find_by!(email: 'bok@onoplus.pl')
inbox = account.inboxes.find_by!(name: 'Allegro · onoplus_pl')
bridge_code = File.read('/app/oms/outbound_bridge.rb')
import_code = File.read('/app/oms/marketplace_import.rb')
checks = 0
before = [Message.count, Conversation.count, Contact.count, ContactInbox.count]

# Suppress UI broadcasts from uncommitted fixtures in this runner only.
OmsOutbound.define_singleton_method(:broadcast) { |_message| nil }
%i[message_created conversation_created conversation_updated].each do |method|
  ActionCableListener.instance.define_singleton_method(method) { |_event| nil }
end

evaluate = lambda do |script, payload, marker|
  old_read = STDIN.method(:read)
  old_stdout = $stdout
  captured = StringIO.new
  begin
    STDIN.define_singleton_method(:read) { JSON.generate(payload) }
    $stdout = captured
    Object.new.instance_eval(script, 'oms-audit-eval')
    line = captured.string.lines.find { |item| item.start_with?(marker) }
    raise 'Missing audit response' unless line
    JSON.parse(line.delete_prefix(marker))
  ensure
    STDIN.define_singleton_method(:read, old_read)
    $stdout = old_stdout
  end
end
call = lambda { |action, params = {}| evaluate.call(bridge_code, {'action' => action, 'account_id' => 1}.merge(params), 'OMS_OUTBOUND_RESULT:') }

ActiveRecord::Base.transaction do
  cfg = InstallationConfig.find_or_initialize_by(name: OmsOutbound::CONFIG_NAME)
  cfg.value = {'enabled' => true, 'account_id' => 1, 'enabled_at' => 1.minute.ago.iso8601,
               'inboxes' => {'allegro:onoplus_pl' => inbox.id, 'aliexpress:aliexpress' => 5}}
  cfg.save!
  contact = account.contacts.create!(name: 'OMS outbox audit - rollback', identifier: 'oms-audit-' + SecureRandom.hex(8))
  ci = ContactInbox.create!(contact: contact, inbox: inbox, source_id: contact.identifier)
  thread_key = 'oms:allegro:onoplus_pl:audit-thread'
  conversation = account.conversations.create!(contact: contact, inbox: inbox, contact_inbox: ci,
    additional_attributes: {'oms_thread_key' => thread_key, 'oms_source' => 'allegro',
      'oms_source_account' => 'onoplus_pl', 'oms_thread_id' => 'audit-thread'})
  make_message = lambda do |attrs = {}|
    conversation.messages.create!({account: account, inbox: inbox, sender: user,
      message_type: :outgoing, private: false, content: 'OMS outbox audit - rollback'}.merge(attrs))
  end
  public_message = make_message.call
  private_message = make_message.call(private: true)
  imported_message = make_message.call(additional_attributes: {'oms_imported' => true}, source_id: 'oms-audit-import')
  raise 'Public reply not queued' unless OmsOutbound.state(public_message)['state'] == 'queued'
  raise 'Private note queued' if OmsOutbound.state(private_message).present?
  raise 'History queued' if OmsOutbound.state(imported_message).present?
  checks += 3
  conversation.update_columns(waiting_since: 5.minutes.ago, first_reply_created_at: nil)
  public_message.send(:execute_after_create_commit_callbacks)
  raise 'Queued reply cleared waiting before API confirmation' unless conversation.reload.waiting_since.present? && conversation.first_reply_created_at.nil?
  checks += 1
  claimed = call.call('claim')['jobs']
  raise 'Claim picked note/history' unless claimed.map { |j| j['id'] } == [public_message.id]
  claim = claimed.first
  raise 'Claim repeated' if call.call('claim')['jobs'].any?
  checks += 2
  identity = {'message_id' => claim['id'], 'claim_token' => claim['claim_token']}

  # Import an echo during an in-flight write. It must wait; incoming is allowed.
  record = {'inbox_id' => inbox.id, 'key' => thread_key, 'contact_key' => contact.identifier,
    'contact_name' => contact.name, 'source' => 'allegro', 'source_account' => 'onoplus_pl',
    'id' => 'audit-thread', 'messages' => [
      {'id' => 'remote-echo', 'at' => Time.current.iso8601, 'direction' => 'outgoing', 'content' => 'OMS echo audit'},
      {'id' => 'remote-incoming', 'at' => Time.current.iso8601, 'direction' => 'incoming', 'content' => 'OMS incoming audit'}]}
  result = evaluate.call(import_code, {'account_id' => 1, 'threads' => [record]}, 'OMS_IMPORT_RESULT:')
  raise 'In-flight echo imported' unless result['messages_created'] == 1 && !conversation.messages.exists?(source_id: thread_key + ':remote-echo')
  checks += 1
  raise 'Attempt denied' unless call.call('attempt', identity)['allowed']
  begin
    call.call('attempt', identity)
    raise 'Duplicate attempt allowed'
  rescue RuntimeError => error
    raise unless error.message.include?('Nieprawidłowy stan')
  end
  checks += 2
  call.call('settle', identity.merge('outcome' => 'accepted', 'remote_id' => 'remote-echo', 'remote_status' => 'VERIFYING'))
  public_message.reload
  raise 'Source ID not saved' unless public_message.source_id == thread_key + ':remote-echo'
  raise 'Success flag missing' unless public_message.additional_attributes['oms_outbound_sent'] == true
  raise 'Accepted reply not assigned' unless conversation.reload.assignee_id == user.id
  raise 'Accepted reply did not update response metrics' unless conversation.first_reply_created_at.present? && conversation.waiting_since.nil?
  raise 'ACK replay unsafe' unless call.call('settle', identity.merge('outcome' => 'accepted', 'remote_id' => 'remote-echo'))['already_settled']
  checks += 5
  result = evaluate.call(import_code, {'account_id' => 1, 'threads' => [record]}, 'OMS_IMPORT_RESULT:')
  raise 'Echo duplicated after ACK' unless result['messages_created'] == 0 && conversation.messages.where(source_id: thread_key + ':remote-echo').count == 1
  checks += 1

  changed = make_message.call
  claim = call.call('claim')['jobs'].find { |j| j['id'] == changed.id }
  changed.update_columns(content: 'Edited after claim')
  begin
    call.call('attempt', {'message_id' => changed.id, 'claim_token' => claim['claim_token']})
    raise 'Changed snapshot allowed'
  rescue RuntimeError => error
    raise unless error.message.include?('Treść lub pliki')
  end
  checks += 1
  identity2 = {'message_id' => changed.id, 'claim_token' => claim['claim_token']}
  call.call('settle', identity2.merge('outcome' => 'failed', 'error' => 'Changed before sending'))
  uncertain = make_message.call
  claim = call.call('claim')['jobs'].find { |j| j['id'] == uncertain.id }
  identity3 = {'message_id' => uncertain.id, 'claim_token' => claim['claim_token']}
  call.call('attempt', identity3)
  call.call('settle', identity3.merge('outcome' => 'uncertain', 'error' => 'Audit timeout'))
  raise 'Uncertain reply requeued' if call.call('claim')['jobs'].any?
  raise 'Uncertain reply not failed in UI' unless uncertain.reload.failed?
  checks += 2
  later_reply = make_message.call
  raise 'New reply bypassed uncertain predecessor' if call.call('claim')['jobs'].any?
  raise 'Blocked successor not explained' unless later_reply.reload.failed? && later_reply.content_attributes['external_error'].include?('niepewny wynik')
  checks += 2
  # Crash recovery does not put a previously attempted write back in the queue.
  old_state = OmsOutbound.state(uncertain).merge('state' => 'sending', 'attempted_at' => 20.minutes.ago.iso8601)
  OmsOutbound.write_state(uncertain, old_state)
  raise 'Stale attempt not recovered' unless call.call('recover')['recovered'] == 1
  raise 'Recovery repeated the send' unless OmsOutbound.state(uncertain.reload)['state'] == 'uncertain'
  checks += 2

  # Reuse fixture conversation to audit every read-only route: no financial action.
  %w[aliexpress emag erli vonhalsky].each do |source|
    conversation.update_columns(additional_attributes: conversation.additional_attributes.merge('oms_source' => source))
    blocked = make_message.call
    raise 'Read-only source accepted public reply' unless blocked.failed? && OmsOutbound.state(blocked)['state'] == 'blocked' && blocked.content_attributes['external_error'].present?
    checks += 1
  end
  puts 'OMS_OUTBOUND_AUDIT:' + {checks: checks, result: 'passed', external_sends: 0}.to_json
  raise ActiveRecord::Rollback
end
raise 'Audit fixtures persisted' unless [Message.count, Conversation.count, Contact.count, ContactInbox.count] == before
puts 'OMS_OUTBOUND_ROLLBACK_OK'
