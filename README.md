# Hit Sync

A functional Flask + SQLite MVP for a tennis partner matchmaking website.

## Included features

- Account registration, login, and logout
- Player profiles with age, gender, city, UTR, WTN, handedness, surface, and practice preference
- Daily one-time availability
- Recurring weekly availability
- Player search filters
- Friend requests and approvals
- Friend groups
- Practice invitations with date, time, court, and notes
- Accept, decline, or cancel practice invitations
- Direct messaging between accepted friends
- Responsive design for desktop and mobile
- SQLite database created automatically

## Run in VS Code

1. Open the `hit_sync` folder in VS Code.
2. Open **Terminal → New Terminal**.
3. Create a virtual environment:

### macOS/Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Windows

```powershell
py -m venv .venv
.venv\Scripts\activate
```

4. Install dependencies:

```bash
pip install -r requirements.txt
```

5. Start the app:

```bash
python app.py
```

6. Open:

```text
http://127.0.0.1:5000
```

## Important before publishing

This is an MVP, not a production deployment. Before allowing real users:

- Replace the development secret key with a strong environment variable.
- Turn off Flask debug mode.
- Add email verification and password reset.
- Add parental/guardian controls for junior players.
- Add blocking, reporting, moderation, and rate limiting.
- Never show a minor's exact home address or live location.
- Add CSRF protection, secure cookies, and production hosting.
- Verify UTR/WTN data only through permitted methods and terms.

## Version 2 updates
- Fixed player filters.
- Find Players only shows people with overlapping daily or weekly availability.
- Added View Schedule pages and overlap times.
- Added Find Friends, which ignores schedule overlap and shows player details.


## Version 3 additions

- Global notification bar for incoming friend requests and hit requests
- Full monthly calendar for accepted hits
- Search by player name or username in Find Players and Find Friends
- Either participant can cancel an accepted hit
- Confirmed hits can be cancelled from the dashboard or calendar
- Reliable mobile navigation menu
- Homepage login button
- Database tables initialize automatically on Render/Gunicorn


## Version 4 additions

- Court Finder page using browser location permission
- Nearby tennis-court suggestions from OpenStreetMap data
- Distance estimates and external map links
- Select a suggested court while creating a hit request
- Exact coordinates are not stored in the Hit Sync database or shown to other users
- Users must explicitly approve browser location access


## Version 5 additions

- All displayed practice, availability, notification, overlap, and calendar times use 12-hour am/pm formatting
- Examples display as `3:00 pm` instead of `15:00`
- Native time inputs remain in place for reliable browser and phone time selection


## Version 6 additions

- Court distances are displayed in miles
- Court Finder hides unnamed map entries and prioritizes real facility, club, operator, or place names
- New accounts are automatically signed in and sent directly to profile setup
- Practice-request date, start time, end time, and note are preserved while choosing a suggested court


## Version 7 additions

- Court Finder only builds results from verified tennis-court map objects
- Unnamed courts are matched to nearby named parks, schools, clubs, recreation grounds, and sports facilities
- A nearby facility name is used only when it is within 350 meters of the verified court
- Results are labeled like `Burleson Park Tennis Courts` or `Highland Park High School Tennis Courts`
- Results without a verified court or reliable facility name are hidden


## Version 8 additions

- Group owners can edit group names
- Friends can view each other's availability from the Friends page
- Profiles can mark availability for paid hits
- Find Players and Find Friends can filter paid-hit profiles
- Profile setup redirects new users to the dashboard
- Cancelling an accepted or pending hit requires a reason
- The other player receives a cancellation notification with the reason
- Group hit invitations send a practice request to every other group member
- Group members can use group messaging
- ZIP codes are geocoded to show approximate player distance in miles
- Distance filters are available in player discovery
- USTA ratings are stored, displayed, and filterable
- Mobile navigation rules were strengthened so all tabs appear on iPhone
