"""Version-locked sidebar customization; refuses to patch an unexpected bundle.

Uses Chatwoot's own reactive menu and SidebarGroup components. No DOM rewriting,
new API calls, tokens or permission changes. Original folder routes remain intact.
"""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
source = (HERE / 'dashboard.original.js').read_text(encoding='utf-8')
assert hashlib.sha256(source.encode()).hexdigest() == '66e1b59c2c40a43029cc52e6e3efcd0910e6a4630c654ca7541c8a1f426423ff', 'Unexpected Chatwoot version'

start = source.index('{name:"Folders",label:c("SIDEBAR.CUSTOM_VIEWS_FOLDER")')
end = source.index(',{name:"Teams",', start)
original_folders = source[start:end]
assert original_folders.count('children:ht.value.map(') == 1

# Only our known stage folders are grouped. Any user-created unrelated folders
# and non-marketplace channels remain in their normal sections.
is_managed = '''view => {
  const split = view.name.lastIndexOf(" — ");
  if (split < 0 || !["Nowe","W trakcie","Zakończone","Nieodczytane"].includes(view.name.slice(split + 3))) return false;
  const inboxCondition = view.query?.payload?.find(condition => condition.attribute_key === "inbox_id" && condition.filter_operator === "equal_to");
  return Le.value.some(inbox => inbox.id === Number(inboxCondition?.values?.[0]) && inbox.name === view.name.slice(0, split));
}'''

replacement = '''...(() => {
  const isManaged = IS_MANAGED;
  const stages = ["Nowe", "W trakcie", "Zakończone", "Nieodczytane"];
  const groups = [...Le.value].sort((a,b) => a.id - b.id).map(inbox => {
    const folders = ht.value.filter(view => isManaged(view) && view.name.startsWith(inbox.name + " — "));
    if (!folders.length) return null;
    return {
      name: "oms-marketplace-" + inbox.id,
      label: inbox.name,
      icon: "i-lucide-mailbox",
      collapsible: true,
      showTreeLine: true,
      children: folders.sort((a,b) => stages.indexOf(a.name.slice(a.name.lastIndexOf(" — ") + 3)) - stages.indexOf(b.name.slice(b.name.lastIndexOf(" — ") + 3))).map(view => ({
        name: "oms-folder-" + view.id,
        label: view.name.slice(view.name.lastIndexOf(" — ") + 3),
        badgeCount: R.value ? Ue.value(view.id) : 0,
        to: s("folder_conversations", {id: view.id})
      }))
    };
  }).filter(Boolean);
  const otherFolders = ht.value.filter(view => !isManaged(view));
  if (otherFolders.length) groups.push({
    name: "Folders", label: c("SIDEBAR.CUSTOM_VIEWS_FOLDER"), icon: "i-lucide-folder",
    collapsible: true, showTreeLine: true,
    children: otherFolders.map(view => ({name: `${view.name}-${view.id}`, label:view.name,
      badgeCount:R.value?Ue.value(view.id):0, to:s("folder_conversations", {id:view.id})}))
  });
  return groups;
})()'''.replace('IS_MANAGED', is_managed)

source = source[:start] + replacement + source[end:]
needle = 'children:Le.value.map(Te=>({name:`${Te.name}-${Te.id}`'
assert source.count(needle) == 1
source = source.replace(needle, 'children:Le.value.filter(inbox => !ht.value.some(view => (' + is_managed + ')(view) && view.name.startsWith(inbox.name + " — "))).map(Te=>({name:`${Te.name}-${Te.id}`')
# Flatten the Conversation section into the main menu, excluding the requested
# unused views. The marketplace groups use the native top-level accordion.
menu_start = source.index('Oe=S(()=>[{name:"Inbox",label:c("SIDEBAR.INBOX")')
array_start = source.index('[', menu_start)
depth, quote, escaped = 0, None, False
for index in range(array_start, len(source)):
    char = source[index]
    if quote:
        if escaped:
            escaped = False
        elif char == '\\':
            escaped = True
        elif char == quote:
            quote = None
        continue
    if char in ('"', "'", '`'):
        quote = char
    elif char == '[':
        depth += 1
    elif char == ']':
        depth -= 1
        if depth == 0:
            array_end = index + 1
            break
else:
    raise RuntimeError('Menu array not found')
assert source[array_end:array_end+2] == ');'
transform = '''.flatMap(item => {
  if (["Captain", "Companies"].includes(item.name)) return [];
  if (item.name !== "Conversation") return [item];
  return item.children.filter(child => !["All", "Mentions", "Participating", "Unattended"].includes(child.name) && (!child.children || child.children.length > 0));
}).reduce((menu, item, index, items) => {
  const families = [
    {prefix:"Allegro · ", name:"oms-allegro", label:"Allegro"},
    {prefix:"eMAG · ", name:"oms-emag", label:"eMAG"}
  ];
  const family = families.find(group => item.name.startsWith("oms-marketplace-") && item.label.startsWith(group.prefix));
  if (family) {
    if (!menu.some(group => group.name === family.name)) menu.push({
      name:family.name, label:family.label, icon:"i-lucide-mailbox",
      children:items.filter(candidate => candidate.name.startsWith("oms-marketplace-") && candidate.label.startsWith(family.prefix)).map(candidate => ({
        ...candidate, label:candidate.label.slice(family.prefix.length), collapsible:true, showTreeLine:true
      }))
    });
    return menu;
  }
  const otherNames = ["Teams","Channels","Labels","Calls","Contacts","Reports","Campaigns","Portals"];
  if (otherNames.includes(item.name)) {
    let other = menu.find(group => group.name === "oms-other");
    if (!other) {
      other = {name:"oms-other", label:"Pozostałe", icon:"i-lucide-folder", children:[]};
      menu.push(other);
    }
    other.children.push(item.children ? {
      ...item, collapsible:true, showTreeLine:true,
      children:item.children.flatMap(child => child.children || [child]).filter(child => child.to)
    } : item);
    return menu;
  }
  menu.push(item);
  return menu;
}, [])'''
source = source[:array_end] + transform + source[array_end:]
(HERE / 'dashboard-BqW1bkNo.js').write_text(source, encoding='utf-8')
manifest = json.loads((HERE / 'manifest.original.json').read_text(encoding='utf-8'))
keys = [key for key, value in manifest.items() if value.get('file') == 'assets/dashboard-BqW1bkNo.js']
assert len(keys) == 1
manifest[keys[0]]['file'] = 'assets/dashboard-oms-marketplaces-v4.js'
(HERE / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
print('Generated marketplace sidebar bundle:', hashlib.sha256(source.encode()).hexdigest())
