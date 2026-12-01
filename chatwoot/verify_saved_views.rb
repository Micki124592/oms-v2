# Run inside Rails. All fixtures remain in a transaction and are rolled back.
require 'json'
account = Account.find(1)
user = account.users.find_by!(email: 'bok@onoplus.pl')
names = ['Allegro · onoplus_pl', 'Allegro · dana24online', 'Allegro · Direct2You', 'Empik', 'AliExpress · Onoplus.pl', 'eMAG · Rumunia', 'eMAG · Bułgaria', 'eMAG · Węgry', 'Erli', 'Media Expert', 'InPost · von Halsky']
inboxes = names.map { |name| account.inboxes.find_by!(name: name) }
stages = ['Nowe', 'W trakcie', 'Zakończone', 'Nieodczytane']
models = [Contact, ContactInbox, Conversation, Message, AgentBot]
before = models.to_h { |model| [model.name, model.count] }
checks = 0
results = []
ActiveRecord::Base.transaction do
  bot = AgentBot.create!(account: account, name: 'OMS filter audit - rollback')
  fixtures = []
  expectations = {}
  now = Time.current
  inboxes.each do |inbox|
    expected = stages.to_h { |stage| [stage, []] }
    %w[open pending snoozed resolved].each do |status|
      %w[unassigned human bot].each do |assignment|
        contact = account.contacts.create!(name: 'OMS filter audit - rollback')
        ci = ContactInbox.create!(contact: contact, inbox: inbox, source_id: SecureRandom.uuid)
        conv = account.conversations.create!(inbox: inbox, contact: contact, contact_inbox: ci)
        incoming = status != 'pending' # pending fixtures have only an activity event: must not be unread
        if incoming
          conv.messages.create!(account: account, inbox: inbox, sender: contact, message_type: :incoming,
                                content: 'OMS audit incoming - rollback', created_at: now - 2.minutes)
        end
        unread = incoming && assignment != 'human'
        conv.update_columns(status: Conversation.statuses.fetch(status),
                            assignee_id: assignment == 'human' ? user.id : nil,
                            assignee_agent_bot_id: assignment == 'bot' ? bot.id : nil,
                            agent_last_seen_at: unread ? nil : now - 1.minute)
        fixtures << conv
        expected[status == 'resolved' ? 'Zakończone' : assignment == 'unassigned' ? 'Nowe' : 'W trakcie'] << conv.id
        expected['Nieodczytane'] << conv.id if unread
      end
    end
    expectations[inbox.id] = expected
  end
  fixture_ids = fixtures.map(&:id)
  query_for = lambda do |inbox, stage|
    folder = account.custom_filters.where(user: user, name: "#{inbox.name} — #{stage}")
    raise "Missing or duplicate #{inbox.name}/#{stage}" unless folder.count == 1
    folder = folder.first
    payload = folder.query.fetch('payload')
    key = payload.find { |condition| condition['attribute_key'] == 'inbox_id' }
    raise 'Incorrect inbox constraint' unless key && key['values'].map(&:to_i) == [inbox.id] && key['filter_operator'] == 'equal_to'
    raise 'Missing unread flag' if stage == 'Nieodczytane' && folder.query['oms_unread_only'] != true
    folder.query
  end
  run_filter = lambda do |query|
    service = Conversations::FilterService.new(ActionController::Parameters.new(query), user, account)
    result = service.perform
    [result[:conversations].map(&:id) & fixture_ids, result[:count][:all_count]]
  end
  inboxes.each do |inbox|
    stages.each do |stage|
      query = query_for.call(inbox, stage)
      actual, count = run_filter.call(query)
      expected = expectations[inbox.id][stage]
      raise "Wrong rows #{inbox.name}/#{stage}: #{actual} != #{expected}" unless actual.sort == expected.sort
      raise "Wrong count #{inbox.name}/#{stage}" if count < expected.length
      checks += 1
    end
    # State changes: read, new incoming message, assignment, resolve and reopen.
    conv = fixtures.find { |item| item.inbox_id == inbox.id && expectations[inbox.id]['Nowe'].include?(item.id) && expectations[inbox.id]['Nieodczytane'].include?(item.id) }
    unread_query = query_for.call(inbox, 'Nieodczytane')
    conv.update_columns(agent_last_seen_at: now)
    raise 'Read item remains unread' if run_filter.call(unread_query).first.include?(conv.id)
    checks += 1
    conv.messages.create!(account: account, inbox: inbox, sender: conv.contact, message_type: :incoming,
                          content: 'OMS audit new incoming - rollback', created_at: now + 1.second)
    raise 'New incoming not unread' unless run_filter.call(unread_query).first.include?(conv.id)
    checks += 1
    conv.update_columns(assignee_id: user.id)
    raise 'Assigned item remains new' if run_filter.call(query_for.call(inbox, 'Nowe')).first.include?(conv.id)
    raise 'Assigned item missing in progress' unless run_filter.call(query_for.call(inbox, 'W trakcie')).first.include?(conv.id)
    checks += 2
    conv.update_columns(status: Conversation.statuses.fetch('resolved'))
    raise 'Resolved item remains in progress' if run_filter.call(query_for.call(inbox, 'W trakcie')).first.include?(conv.id)
    raise 'Resolved item not closed' unless run_filter.call(query_for.call(inbox, 'Zakończone')).first.include?(conv.id)
    checks += 2
    conv.update_columns(status: Conversation.statuses.fetch('open'))
    raise 'Reopened item still closed' if run_filter.call(query_for.call(inbox, 'Zakończone')).first.include?(conv.id)
    raise 'Reopened item not in progress' unless run_filter.call(query_for.call(inbox, 'W trakcie')).first.include?(conv.id)
    checks += 2
    results << {inbox: inbox.name, stages: 4, checks: 12, result: 'passed'}
  end
  puts 'OMS_FILTER_AUDIT:' + {inboxes: inboxes.length, folders: inboxes.length * stages.length,
                              fixtures: fixtures.length, checks: checks, results: results}.to_json
  raise ActiveRecord::Rollback
end
models.each { |model| raise "Fixture cleanup failed: #{model}" unless model.count == before[model.name] }
puts 'OMS_ROLLBACK_VERIFIED: no fixture records persisted'
