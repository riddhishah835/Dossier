from database import init_db, save_session, get_session, list_sessions, update_history

init_db()
save_session('test123', 'demo.pdf', 5, '2026-07-06T10:00:00')

print(get_session('test123'))
print(list_sessions())

update_history('test123', [{'role': 'user', 'content': 'hi'}])

print(get_session('test123'))