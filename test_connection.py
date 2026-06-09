import httpx

URL = "https://asyksyuayiybxjqdplpo.supabase.co/rest/v1/contact"
KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImFzeWtzeXVheWl5YnhqcWRwbHBvIiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODEwMDg0MTMsImV4cCI6MjA5NjU4NDQxM30.IX-4SK_Ez4sx7DuIpz230aPFoJYahybGuhtOf_xR0dI"

HEADERS = {
    "apikey": KEY,
    "Authorization": "Bearer " + KEY,
    "Content-Type": "application/json",
    "Prefer": "resolution=merge-duplicates",
}

print("Testing direct HTTP to Supabase...")
r = httpx.post(URL, headers=HEADERS, content='[{"uuid":"test-123","short_name":"Test"}]', verify=False)
print("Status:", r.status_code)
print("Response:", r.text[:300])

if r.status_code in (200, 201):
    print("\nSUCCESS — direct HTTP works!")
    print("Now run: python migrate_to_supabase.py")
else:
    print("\nFAILED — check Supabase RLS policies")
