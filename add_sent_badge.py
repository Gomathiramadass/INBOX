with open('C:\\INBOX\\InboxPilot.html', 'r', encoding='utf-8') as f:
    content = f.read()

old = '<b>${e.f}<span class="mo">${e.t}</span></b>'
new = '<b>${e.f}${e.d==="sent"?`<span class="sent-badge">Sent</span>`:""}<span class="mo">${e.t}</span></b>'

if old in content:
    content = content.replace(old, new, 1)
    with open('C:\\INBOX\\InboxPilot.html', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Replacement successful')
else:
    print('Pattern not found')