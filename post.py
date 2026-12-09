# Posts the media file (MEDIA) with ad.txt as caption, from the Telegram account in TG_SESSION,
# to every chat listed in chats.txt.
#
# If SEND_AT is set (e.g. "08:00"), nothing is sent right away: each post is handed to
# Telegram as a scheduled message for the next SEND_AT in Toronto time, so it goes out on
# time even when GitHub starts the job hours late. Posts are spaced 30 s apart, and a group
# that already has a post scheduled for that day is skipped, so a late run never doubles up.
import os, re, asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from telethon import TelegramClient
from telethon.sessions import StringSession

MEDIA = os.environ.get("MEDIA", "ad.mp4")
CHATS_FILE = os.environ.get("CHATS_FILE", "chats.txt")
CAPTION_FILE = os.environ.get("CAPTION_FILE", "ad.txt")
SEND_AT = os.environ.get("SEND_AT", "").strip()          # "HH:MM", empty = post now
TZ = ZoneInfo(os.environ.get("SEND_TZ", "America/Toronto"))

def next_send_time():
    h, m = map(int, SEND_AT.split(":"))
    now = datetime.now(TZ)
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if t <= now + timedelta(minutes=5):   # too close or already past -> next day
        t += timedelta(days=1)
    return t

def clean(s):
    # keep letters/digits only so emojis, flags and extra spaces don't break name matching
    return re.sub(r"[^\w]+", " ", s).strip().lower()

def read_targets():
    targets = []
    for line in open(CHATS_FILE, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        topic = None
        if "|" in line:
            line, t = [p.strip() for p in line.rsplit("|", 1)]
            topic = int(t)
        targets.append((line, topic))
    return targets

async def main():
    client = TelegramClient(StringSession(os.environ["TG_SESSION"]),
                            int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"])
    await client.start()
    caption = open(CAPTION_FILE, encoding="utf-8").read().strip()

    send_at = next_send_time() if SEND_AT else None
    if send_at:
        print("Scheduling posts for", send_at.strftime("%a %Y-%m-%d %I:%M %p %Z"))

    dialogs = [d async for d in client.iter_dialogs() if d.is_group or d.is_channel]

    def find_by_name(name):
        want = clean(name)
        exact = [d for d in dialogs if clean(d.name) == want]
        if exact:
            return exact[0].entity
        partial = [d for d in dialogs if want in clean(d.name)]
        if len(partial) > 1:
            print("  Note: several chats match", repr(name), "- using", repr(partial[0].name))
        return partial[0].entity if partial else None

    for i, (name, topic) in enumerate(read_targets()):
        label = name + (f" (topic {topic})" if topic else "")
        try:
            if name.startswith("@") or name.lstrip("-").isdigit():
                target = int(name) if name.lstrip("-").isdigit() else name
            else:
                target = find_by_name(name)
                if target is None:
                    print("Not found in your chats:", label)
                    continue
            if send_at:
                when = send_at + timedelta(seconds=30 * i)
                already = [m async for m in client.iter_messages(target, scheduled=True)
                           if m.date and m.date.astimezone(TZ).date() == when.date()]
                if already:
                    print("Already scheduled for that day, skipping:", label)
                    continue
                await client.send_file(target, MEDIA, caption=caption,
                                       supports_streaming=True, reply_to=topic,
                                       schedule=when)
                print("Scheduled for", when.strftime("%I:%M:%S %p"), "->", label)
                await asyncio.sleep(3)
                continue
            await client.send_file(target, MEDIA, caption=caption,
                                   supports_streaming=True, reply_to=topic)
            print("Posted to", label)
        except Exception as e:
            print("Failed for", label, "-", e)
        await asyncio.sleep(30)
    await client.disconnect()

asyncio.run(main())
