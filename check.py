import os, requests
from dotenv import load_dotenv
import pathlib

load_dotenv(pathlib.Path(__file__).parent / ".env")

uid = os.environ["OMI_USER_ID"]
key = os.environ["OMI_API_KEY"]
headers = {"Authorization": f"Bearer {key}"}

conv_id = "d55f54da-fae7-4a88-919c-eaeb0dfa6fe8"
url = f"https://api.omi.me/v1/conversations/{conv_id}"
r = requests.get(url, params={"uid": uid}, headers=headers, timeout=30)
print(f"GET /conversations/{{id}}: {r.status_code}")
print(r.text[:500])

print()

url2 = "https://api.omi.me/v1/conversations"
r2 = requests.get(url2, params={"uid": uid}, headers=headers, timeout=30)
print(f"GET /conversations: {r2.status_code}")
print(r2.text[:1500])
