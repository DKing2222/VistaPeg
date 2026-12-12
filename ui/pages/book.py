"""Book a tour: the traveller picks a day and a free time, then sends a request.

The page reads the itinerary (its title and its duration in minutes), the
guide's calendar (working hours and time off) and the bookings already made,
and works out by itself which start times can hold the whole tour:

- A same-day tour (under 1440 minutes) can start every 30 minutes from the
  opening time, as long as it ends by the closing time and does not touch
  any time off or any pending or confirmed booking that day.
- A tour of whole days (a multiple of 1440 minutes) starts at the opening
  time of its first day and ends at the closing time of its last. Every one
  of those days must be a working day with no time off and no booking.

Just before sending, the page reads the calendar and the bookings again and
checks the time is still free, so two travellers cannot take the same slot.
The request is saved as "pending" for the guide to confirm.

Times are the guide's local wall-clock time. Workpeg only lets signed-in
members of the business read and write its tables, so for now this page
works for them, not for anonymous visitors.
"""
from workpeg.ui import (
    App, State, Padding, Column, Row, Wrap, Container, ConstrainedBox,
    Expanded, Spacer, Text, Icon, Button, Image, Tag, Pill, Input, TextInput,
    TextArea, Select, CalendarDatePicker, biz_url, dates, navigate, route,
    set_title, store, toast, user, workpeg,
)

from components import EmptyState, ErrorState, LoadingState

ITINERARIES = "vistapeg_itineraries"
PROFILE = "vistapeg_profile"
CALENDAR = "vistapeg_calendar"
BOOKINGS = "vistapeg_bookings"
LIMIT = 500
STEP = 30                  # minutes between two possible start times


class BookPage(App):
    itinerary_id = State(0)
    loading = State(True)
    error = State("")
    closed = State(False)      # this tour takes no bookings
    closed_reason = State("")
    book_table = State("")
    cal_table = State("")

    # The tour.
    tour = State("")
    cover = State("")
    minutes = State(0)
    duration = State("")
    full_days = State(False)
    guide_name = State("")

    # The guide's calendar.
    work_days = State(["1", "2", "3", "4", "5", "6", "7"])
    opens = State("08:00")
    closes = State("18:00")
    blocks = State([])         # {"date", "end_date", "all_day", "from", "to"}
    taken = State([])          # {"starts", "ends"} of pending and confirmed
    off_weekdays = State([])   # for the picker: weekdays not worked
    off_dates = State([])      # for the picker: whole days off
    today = State("")

    # The traveller's choice.
    day = State(None)
    slots = State([])          # {"key", "starts", "ends", "label"}
    slot = State("")           # the chosen slot's key
    name = State("")
    email = State("")
    phone = State("")
    people = State("1")
    message = State("")
    sending = State(False)
    sent = State(False)
    sent_when = State("")

    async def on_mount(self):
        store.page_title = "Book this tour"
        set_title("Book this tour")
        # route.* is a live read of the URL: capture it before any await.
        self.itinerary_id = int(route.itinerary_id)
        self.today = dates.today()
        # A signed-in traveller's details are filled in for them.
        self.name = f"{user.first_name} {user.last_name}".strip()
        self.email = user.email
        await self.load()

    # --- Reading --------------------------------------------------------

    async def load(self):
        try:
            tables = await workpeg.get_tables(ITINERARIES)
            cal = await workpeg.get_tables(CALENDAR)
            book = await workpeg.get_tables(BOOKINGS)
            if len(tables) == 0:
                self.close_with("This tour is not available here.")
            else:
                row = await workpeg.get_row(tables[0]["uuid"],
                                            self.itinerary_id)
                self.read_tour(row)
                await self.read_guide()
                if len(cal) == 0 or len(book) == 0:
                    self.close_with("The guide does not take bookings "
                                    "online yet.")
                elif self.minutes <= 0:
                    self.close_with("The guide has not set how long this "
                                    "tour lasts, so it cannot be booked "
                                    "online yet.")
                else:
                    self.cal_table = cal[0]["uuid"]
                    self.book_table = book[0]["uuid"]
                    await self.read_calendar()
            self.error = ""
        except Exception as e:
            self.error = e.message
        self.loading = False

    def close_with(self, reason):
        self.closed = True
        self.closed_reason = reason

    def read_tour(self, row):
        self.tour = row["data"]["title"]
        self.cover = row["data"].get("cover_url", "")
        minutes = row["data"].get("duration_minutes", None)
        self.minutes = (int(minutes) if minutes is not None and minutes != ""
                        else 0)
        self.full_days = self.minutes >= 1440 and self.minutes % 1440 == 0
        self.duration = self.duration_label(self.minutes)
        set_title(f"Book {self.tour}")
        store.page_title = f"Book {self.tour}"

    async def read_guide(self):
        tables = await workpeg.get_tables(PROFILE)
        if len(tables) > 0:
            rows = await workpeg.get_rows(tables[0]["uuid"], limit=1)
            if len(rows) > 0:
                self.guide_name = rows[0]["data"].get("name", "")

    async def read_calendar(self):
        cal_rows = await workpeg.get_rows(self.cal_table, limit=LIMIT)
        book_rows = await workpeg.get_rows(self.book_table, limit=LIMIT)
        hours = next((r for r in cal_rows if r["data"]["kind"] == "hours"),
                     None)
        if hours is not None:
            days = hours["data"].get("days", "1,2,3,4,5,6,7")
            self.work_days = [d for d in ["1", "2", "3", "4", "5", "6", "7"]
                              if d in days]
            self.opens = hours["data"].get("opens", "08:00")
            self.closes = hours["data"].get("closes", "18:00")
        blocks = []
        off_dates = []
        for r in cal_rows:
            if r["data"]["kind"] == "block":
                d = r["data"]
                date = d.get("date", "")
                end_date = d.get("end_date", "") or date
                all_day = d.get("all_day", True) == True
                blocks.append({"date": date, "end_date": end_date,
                               "all_day": all_day,
                               "from": d.get("from_time", "00:00"),
                               "to": d.get("to_time", "23:59")})
                if all_day:
                    n = dates.days_between(date, end_date)
                    for k in range(n + 1 if n is not None and n < 366
                                   else 1):
                        off_dates.append(dates.add_days(date, k))
        self.blocks = blocks
        self.off_dates = off_dates
        self.off_weekdays = [int(d) for d in ["1", "2", "3", "4", "5", "6",
                                              "7"]
                             if d not in self.work_days]
        self.taken = [{"starts": r["data"]["starts"],
                       "ends": r["data"]["ends"]}
                      for r in book_rows
                      if r["data"].get("status", "pending") != "declined"]

    async def retry(self):
        self.loading = True
        self.error = ""
        await self.load()

    # --- Working out free times -----------------------------------------

    def mins(self, time):
        return int(time[:2]) * 60 + int(time[3:5])

    def busy_on(self, day):
        """Busy minute ranges [from, to] on `day`, from midnight."""
        busy = []
        for b in self.blocks:
            if b["date"] <= day and day <= b["end_date"]:
                if b["all_day"]:
                    busy.append([0, 1440])
                else:
                    busy.append([self.mins(b["from"]), self.mins(b["to"])])
        for t in self.taken:
            first = t["starts"][:10]
            last = t["ends"][:10]
            if first <= day and day <= last:
                start = self.mins(t["starts"][11:16]) if first == day else 0
                end = self.mins(t["ends"][11:16]) if last == day else 1440
                busy.append([start, end])
        return busy

    def works_on(self, day):
        return f"{dates.weekday(day)}" in self.work_days

    def free_slots(self, day):
        if day is None or day < self.today:
            return []
        opens = self.mins(self.opens)
        closes = self.mins(self.closes)
        now = dates.now()
        late = self.mins(now[11:16]) if day == self.today else -1
        if self.full_days:
            days = self.minutes // 1440
            if opens <= late:
                return []          # today's start time has passed
            for k in range(days):
                d = dates.add_days(day, k)
                if not self.works_on(d) or len(self.busy_on(d)) > 0:
                    return []
            last = dates.add_days(day, days - 1)
            when = (dates.format(day, "medium") if days == 1
                    else dates.format_range(day, last, "medium"))
            return [{"key": day, "starts": f"{day}T{self.opens}",
                     "ends": f"{last}T{self.closes}",
                     "label": f"{when}, {self.opens} – {self.closes}"}]
        if not self.works_on(day):
            return []
        busy = self.busy_on(day)
        slots = []
        for start in range(opens, closes - self.minutes + 1, STEP):
            end = start + self.minutes
            free = start > late and all(not (start < b[1] and b[0] < end)
                                        for b in busy)
            if free:
                starts = dates.make_time(start // 60, start % 60)
                ends = dates.make_time(end // 60, end % 60)
                slots.append({"key": starts,
                              "starts": f"{day}T{starts}",
                              "ends": f"{day}T{ends}",
                              "label": f"{starts} – {ends}"})
        return slots

    def duration_label(self, minutes):
        """1440 -> "1 day", 150 -> "2 h 30 min", 45 -> "45 min"."""
        if minutes >= 1440 and minutes % 1440 == 0:
            days = minutes // 1440
            return "1 day" if days == 1 else f"{days} days"
        hours = minutes // 60
        mins = minutes % 60
        if hours > 0 and mins > 0:
            return f"{hours} h {mins} min"
        elif hours > 0:
            return f"{hours} h"
        else:
            return f"{mins} min"

    # --- The traveller's choices ----------------------------------------

    def pick_day(self, value):
        self.day = value
        self.slots = self.free_slots(value)
        # A whole-days tour has one possible slot: take it.
        self.slot = (self.slots[0]["key"]
                     if self.full_days and len(self.slots) > 0 else "")

    def pick_slot(self, key):
        self.slot = key

    def set_name(self, value):
        self.name = value

    def set_email(self, value):
        self.email = value.strip()

    def set_phone(self, value):
        self.phone = value

    def set_people(self, value):
        self.people = value or "1"

    def set_message(self, value):
        self.message = value

    def problem(self):
        if self.day is None or self.slot == "":
            return "Pick a day and a time first."
        if self.name.strip() == "":
            return "Enter your name."
        if self.email == "" and self.phone.strip() == "":
            return "Add an email or a phone number so the guide can " \
                   "reach you."
        if self.email != "" and ("@" not in self.email
                                 or "." not in self.email):
            return "This email address is not valid."
        return ""

    async def send(self):
        if self.sending or self.book_table == "":
            return
        reason = self.problem()
        if reason != "":
            toast(reason, kind="warning")
            return
        self.sending = True
        try:
            # Read again: someone may have booked this time meanwhile.
            await self.read_calendar()
            slots = self.free_slots(self.day)
            chosen = next((s for s in slots if s["key"] == self.slot), None)
            if chosen is None:
                self.slots = slots
                self.slot = ""
                toast("This time was just taken. Please pick another one.",
                      kind="warning")
            else:
                top = await workpeg.get_rows(self.book_table, limit=1)
                position = top[0]["position"] + 1000 if len(top) > 0 else 1000
                await workpeg.add_row(self.book_table, {
                    "data": {
                        "itinerary_id": self.itinerary_id,
                        "tour": self.tour,
                        "starts": chosen["starts"],
                        "ends": chosen["ends"],
                        "people": int(self.people),
                        "name": self.name.strip(),
                        "email": self.email,
                        "phone": self.phone.strip(),
                        "message": self.message.strip(),
                        "status": "pending",
                        "account": user.email,
                    },
                    "position": position,
                })
                self.sent_when = (f"{dates.format(self.day, 'long')}, "
                                  f"{chosen['label']}"
                                  if not self.full_days else chosen["label"])
                self.sent = True
        except Exception as e:
            toast(e.message, kind="danger")
        self.sending = False

    def back(self):
        navigate(biz_url(f"/view/{self.itinerary_id}"))

    # --- Drawing --------------------------------------------------------

    def build(self):
        return Padding(
            ConstrainedBox(self.body(), max_width=720),
            all=24,
        )

    def body(self):
        if self.loading:
            return LoadingState("Loading the guide's calendar...")
        elif self.error != "":
            return ErrorState(
                self.error,
                Button("Try again", variant="outline-gray", icon="refresh",
                       on_click=self.retry),
            )
        elif self.closed:
            return EmptyState(
                "calendar-off", "Online booking is not open",
                f"{self.closed_reason} You can still contact the guide "
                f"from the tour page.",
                Button("Back to the tour", variant="outline-gray",
                       icon="arrow-left", on_click=self.back),
            )
        elif self.sent:
            return EmptyState(
                "circle-check", "Request sent",
                f"{self.tour}, {self.sent_when}. {self.guide_name or 'The guide'} "
                f"will confirm it and contact you.",
                Button("Back to the tour", variant="outline-gray",
                       icon="arrow-left", on_click=self.back),
            )
        else:
            return Column(
                self.header(),
                Container(self.when_card(), variant="card", padding=24),
                Container(self.details_card(), variant="card", padding=24),
                Row(Spacer(), self.send_button()),
                gap=24,
            )

    def header(self):
        return Column(
            Button("Back to the tour", variant="link-gray",
                   icon="arrow-left", on_click=self.back),
            Image(self.cover, alt=f"Cover of {self.tour}", height=180,
                  radius=12, visible=self.cover[:8] == "https://"),
            Text(f"Book {self.tour}", variant="title", heading=1),
            Wrap(
                Tag(self.duration, tone="neutral", icon="clock"),
                Tag(f"With {self.guide_name}", tone="neutral", icon="user",
                    visible=self.guide_name != ""),
                spacing=8, run_spacing=8,
            ),
            gap=8, align="start",
        )

    def when_card(self):
        return Column(
            Text("When", variant="heading"),
            Text(f"Days the guide does not work are greyed out. Times are "
                 f"the guide's local time, between {self.opens} and "
                 f"{self.closes}.", variant="muted"),
            CalendarDatePicker(
                value=self.day, on_change=self.pick_day,
                first_date=self.today,
                disabled_weekdays=self.off_weekdays,
                disabled_dates=self.off_dates,
                label="Pick a day for the tour",
            ),
            self.slot_picker(),
            gap=16,
        )

    def slot_picker(self):
        if self.day is None:
            return Text("Pick a day to see the free times.",
                        variant="muted")
        elif len(self.slots) == 0 and self.full_days:
            return Text(f"The {self.duration} from this day are not all "
                        f"free. Try another first day.", tone="warning")
        elif len(self.slots) == 0:
            return Text("No free time for this tour on this day. Try "
                        "another day.", tone="warning")
        elif self.full_days:
            return Tag(self.slots[0]["label"], tone="success",
                       icon="calendar-check")
        else:
            return Column(
                Text(f"Free start times ({self.duration} each)",
                     variant="label"),
                Wrap(
                    *[Pill(s["label"], selected=self.slot == s["key"],
                           on_click=lambda: self.pick_slot(s["key"]),
                           size="md", key=f"slot-{s['key']}")
                      for s in self.slots],
                    spacing=8, run_spacing=8,
                ),
                gap=8,
            )

    def details_card(self):
        return Column(
            Text("Your details", variant="heading"),
            Text("The guide uses them to confirm your booking.",
                 variant="muted"),
            Input(TextInput(value=self.name, on_change=self.set_name,
                            placeholder="Your full name",
                            autocomplete="name"),
                  label="Name"),
            Wrap(
                Input(TextInput(value=self.email, on_change=self.set_email,
                                type="email", placeholder="you@example.com",
                                autocomplete="email"),
                      label="Email"),
                Input(TextInput(value=self.phone, on_change=self.set_phone,
                                type="tel", placeholder="+243 970 000 000",
                                autocomplete="tel"),
                      label="Phone"),
                spacing=16, run_spacing=16,
            ),
            Select(options=["1", "2", "3", "4", "5", "6", "7", "8", "9",
                            "10", "11", "12", "13", "14", "15", "16", "17",
                            "18", "19", "20"],
                   value=self.people, on_change=self.set_people,
                   label="People"),
            Input(TextArea(value=self.message, on_change=self.set_message,
                           rows=3,
                           placeholder="Anything the guide should know?"),
                  label="Message (optional)"),
            gap=16,
        )

    def send_button(self):
        if self.sending:
            return Button("Sending...", size="lg", disabled=True)
        else:
            return Button("Request booking", size="lg",
                          icon="calendar-check", on_click=self.send)
