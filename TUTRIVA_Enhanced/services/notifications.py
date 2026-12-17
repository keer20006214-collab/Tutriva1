"""Small transactional notification helper."""

def notify(cur, user_id, title, message, link=None):
    if not user_id:
        return
    cur.execute(
        "INSERT INTO notifications (user_id,title,message,link) VALUES (%s,%s,%s,%s)",
        (user_id, str(title)[:120], str(message)[:500], (link or None)),
    )
