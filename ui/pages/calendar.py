"""Calendar & bookings: the guide's availability and the requests it gets.

Two tables of this business hold it:

- "vistapeg_calendar": one "hours" row (the working weekdays, and the
  opening and closing times) and one "block" row per time off (a day, a run
  of days, or a time range on those days).
- "vistapeg_bookings": one row per request a traveller sent from an
  itinerary's booking page, with its status: pending, confirmed or declined.

The page has two tabs. Calendar sets the working hours, shows a month with a
dot on every booked day, and lists what a picked day holds, where the guide
can take a day off or block a time. Bookings lists the requests, newest
first by date of the tour, and opens one to confirm it, contact the
traveller, decline it or delete it.

Dates and times are ISO text ("2026-12-20", "09:30", "2026-12-20T09:30"):
they sort and compare as text, and they are the guide's local wall-clock
time.
"""
from workpeg.ui import (
    App, State, Padding, Column, Row, Wrap, Container, ConstrainedBox,
    Expanded, Spacer, Text, Icon, Button, Link, Tag, Dot, Modal, Tabs, Tab,
    ToggleGroup, ToggleButton, Switch, Input, TextInput, DateInput,
    TimeInput, CalendarDatePicker, dates, on_table_change, set_title, store,
    toast, workpeg,
)

from components import EmptyState, ErrorState, LoadingState, PageHeader

CALENDAR = "vistapeg_calendar"
BOOKINGS = "vistapeg_bookings"
LIMIT = 500                # rows read from each table
DEFAULT_DAYS = "1,2,3,4,5,6,7"
DEFAULT_OPENS = "08:00"
DEFAULT_CLOSES = "18:00"


class CalendarPage(App):
    cal_table = State("")      # per page: a table uuid belongs to ONE business
    book_table = State("")
    loading = State(True)
    error = State("")
    needs_setup = State(False)
    setting_up = State(False)
    capped = State(False)      # a read came back full: say so

    # Working hours, as the pickers hold them.
    hours_id = State(0)        # the "hours" row, 0 until saved once
    work_days = State(["1", "2", "3", "4", "5", "6", "7"])
    opens = State("08:00")
    closes = State("18:00")
    saving_hours = State(False)

    # Everything read, worked out once in load():
    # blocks: {"id", "date", "end_date", "all_day", "from_time", "to_time",
    #          "note", "label"}
    # bookings: {"id", "tour", "starts", "ends", "date", "end_date",
    #            "people", "name", "email", "phone", "message", "status",
    #            "account", "when", "requested", "phone_href", "email_href"}
    blocks = State([])
    bookings = State([])
    # How the month colours each day, worked out in load():
    # day_marks: day -> "c" (a confirmed booking), "p" (a pending one) or
    # "cp" (both); time_off: day -> "all" (a whole day off) or "part" (some
    # hours off).
    day_marks = State({})
    time_off = State({})

    # The Calendar tab's picked day and what it holds.
    day = State("")
    day_label = State("")
    day_bookings = State([])
    day_blocks = State([])
    day_off_hours = State(False)  # the picked weekday is not a working day

    # Which tab is open: 0 Calendar, 1 Bookings. Held here so the open tab
    # survives the re-render any click inside it causes.
    tab = State(0)

    # The Bookings tab.
    status_filter = State("pending")
    shown = State([])
    pending_count = State(0)
    confirmed_count = State(0)
    declined_count = State(0)

    # Dialogs.
    detail = State({})
    showing = State(False)
    acting = State(False)
    confirming = State(False)  # asking before a delete
    confirm_kind = State("")   # "booking" or "block"
    confirm_id = State(0)
    confirm_text = State("")
    blocking = State(False)    # the "time off" dialog
    b_from = State("")
    b_to = State("")
    b_all_day = State(True)
    b_start = State("09:00")
    b_end = State("12:00")
    b_note = State("")
    saving_block = State(False)

    async def on_mount(self):
        store.page_title = "Calendar & bookings"
        set_title("Calendar & bookings")
        on_table_change(self.changed)      # register BEFORE the first await
        self.day = dates.today()
        await self.load()

    async def changed(self, event):
        await self.load()

    # --- Reading --------------------------------------------------------

    async def find_tables(self):
        cal = await workpeg.get_tables(CALENDAR)
        book = await workpeg.get_tables(BOOKINGS)
        self.cal_table = cal[0]["uuid"] if len(cal) > 0 else ""
        self.book_table = book[0]["uuid"] if len(book) > 0 else ""
        self.needs_setup = self.cal_table == "" or self.book_table == ""

    async def load(self):
        try:
            if self.cal_table == "" or self.book_table == "":
                await self.find_tables()
            if not self.needs_setup:
                cal_rows = await workpeg.get_rows(self.cal_table, limit=LIMIT)
                book_rows = await workpeg.get_rows(self.book_table,
                                                   limit=LIMIT)
                self.capped = (len(cal_rows) == LIMIT
                               or len(book_rows) == LIMIT)
                self.read_calendar(cal_rows)
                self.read_bookings(book_rows)
                self.pick_day(self.day)
                self.filter_bookings()
            self.error = ""
        except Exception as e:
            self.error = e.message
        self.loading = False

    def read_calendar(self, rows):
        hours = next((r for r in rows if r["data"]["kind"] == "hours"), None)
        if hours is not None:
            days = hours["data"].get("days", DEFAULT_DAYS)
            self.hours_id = hours["id"]
            self.work_days = [d for d in ["1", "2", "3", "4", "5", "6", "7"]
                              if d in days]
            self.opens = hours["data"].get("opens", DEFAULT_OPENS)
            self.closes = hours["data"].get("closes", DEFAULT_CLOSES)
        blocks = []
        time_off = {}
        for r in rows:
            if r["data"]["kind"] == "block":
                d = r["data"]
                date = d.get("date", "")
                end_date = d.get("end_date", "") or date
                all_day = d.get("all_day", True) == True
                start = d.get("from_time", "")
                end = d.get("to_time", "")
                when = (dates.format(date, "medium") if end_date == date
                        else dates.format_range(date, end_date, "medium"))
                hours_text = "All day" if all_day else f"{start} – {end}"
                blocks.append({"id": r["id"], "date": date,
                               "end_date": end_date, "all_day": all_day,
                               "from_time": start, "to_time": end,
                               "note": d.get("note", ""),
                               "label": f"{when} · {hours_text}"})
                n = dates.days_between(date, end_date)
                for k in range(n + 1 if n is not None and n < 366 else 1):
                    day = dates.add_days(date, k)
                    if all_day or time_off.get(day, "") == "all":
                        time_off[day] = "all"
                    else:
                        time_off[day] = "part"
        self.blocks = blocks
        self.time_off = time_off

    def read_bookings(self, rows):
        # Sorted by the tour's start, soonest first. sorted() takes plain
        # values only, so sort "start|id" keys and look each row up again.
        keys = sorted([f"{r['data']['starts']}|{r['id']}" for r in rows])
        ordered = []
        for k in keys:
            row = next((r for r in rows
                        if f"{r['data']['starts']}|{r['id']}" == k), None)
            if row is not None:
                ordered.append(row)
        bookings = []
        marks = {}
        for r in ordered:
            d = r["data"]
            starts = d["starts"]
            ends = d["ends"]
            date = starts[:10]
            end_date = ends[:10]
            if date == end_date:
                when = (f"{dates.format(date, 'weekday_short')}, "
                        f"{dates.format(date, 'medium')} · "
                        f"{starts[11:16]} – {ends[11:16]}")
            else:
                when = (f"{dates.format_range(date, end_date, 'medium')} · "
                        f"from {starts[11:16]}")
            phone = d.get("phone", "")
            digits = "".join([ch for ch in phone if ch != " "])
            email = d.get("email", "")
            status = d.get("status", "pending")
            people = d.get("people", 1)
            bookings.append({
                "id": r["id"], "tour": d.get("tour", ""),
                "starts": starts, "ends": ends,
                "date": date, "end_date": end_date,
                "people": people,
                "people_label": ("1 person" if people == 1
                                 else f"{people} people"),
                "name": d.get("name", ""), "email": email, "phone": phone,
                "message": d.get("message", ""), "status": status,
                "account": d.get("account", ""),
                "when": when,
                "requested": dates.format(
                    dates.to_epoch(r["created_at"][:19], "UTC"), "medium"),
                "phone_href": f"tel:{digits}" if digits != "" else "",
                "email_href": f"mailto:{email}" if email != "" else "",
            })
            if status != "declined":
                # A dot on every day the booking covers (14 days at most):
                # "c" for confirmed, "p" for pending, "cp" for both.
                mark = "c" if status == "confirmed" else "p"
                n = dates.days_between(date, end_date)
                for k in range(n + 1 if n is not None and n < 14 else 1):
                    day = dates.add_days(date, k)
                    had = marks.get(day, "")
                    if mark not in had:
                        marks[day] = "cp" if had != "" else mark
        self.bookings = bookings
        self.day_marks = marks
        self.pending_count = len([b for b in bookings
                                  if b["status"] == "pending"])
        self.confirmed_count = len([b for b in bookings
                                    if b["status"] == "confirmed"])
        self.declined_count = len([b for b in bookings
                                   if b["status"] == "declined"])

    async def retry(self):
        self.loading = True
        await self.load()

    async def set_up(self):
        if self.setting_up or not self.needs_setup:
            return
        self.setting_up = True
        try:
            if self.cal_table == "":
                made = await workpeg.create_table({
                    "name": "VistaPeg calendar",
                    "namespace": CALENDAR,
                    "permission": "760",
                    "columns": [
                        {"id": "kind", "name": "Kind (hours or block)",
                         "type": "text", "position": 1000, "required": True},
                        {"id": "days", "name": "Working weekdays (1-7)",
                         "type": "text", "position": 2000},
                        {"id": "opens", "name": "Opens", "type": "text",
                         "position": 3000},
                        {"id": "closes", "name": "Closes", "type": "text",
                         "position": 4000},
                        {"id": "date", "name": "First day off",
                         "type": "text", "position": 5000},
                        {"id": "end_date", "name": "Last day off",
                         "type": "text", "position": 6000},
                        {"id": "all_day", "name": "All day",
                         "type": "boolean", "position": 7000},
                        {"id": "from_time", "name": "Blocked from",
                         "type": "text", "position": 8000},
                        {"id": "to_time", "name": "Blocked until",
                         "type": "text", "position": 9000},
                        {"id": "note", "name": "Note", "type": "text",
                         "position": 10000},
                    ],
                })
                self.cal_table = made["uuid"]
            if self.book_table == "":
                made = await workpeg.create_table({
                    "name": "VistaPeg bookings",
                    "namespace": BOOKINGS,
                    "permission": "760",
                    "columns": [
                        {"id": "itinerary_id", "name": "Itinerary",
                         "type": "number", "position": 1000,
                         "required": True},
                        {"id": "tour", "name": "Tour", "type": "text",
                         "position": 2000},
                        {"id": "starts", "name": "Starts",
                         "type": "text", "position": 3000, "required": True},
                        {"id": "ends", "name": "Ends", "type": "text",
                         "position": 4000, "required": True},
                        {"id": "people", "name": "People", "type": "number",
                         "position": 5000,
                         "options": {"min": 1, "decimal_places": 0}},
                        {"id": "name", "name": "Name", "type": "text",
                         "position": 6000, "required": True},
                        {"id": "email", "name": "Email", "type": "text",
                         "position": 7000},
                        {"id": "phone", "name": "Phone", "type": "text",
                         "position": 8000},
                        {"id": "message", "name": "Message", "type": "text",
                         "position": 9000},
                        {"id": "status", "name": "Status", "type": "text",
                         "position": 10000, "required": True},
                        {"id": "account", "name": "Signed-in account",
                         "type": "text", "position": 11000},
                    ],
                })
                self.book_table = made["uuid"]
            self.needs_setup = False
            await self.load()
        except Exception as e:
            await self.find_tables()       # someone else may have made them
            if self.needs_setup:
                toast(e.message, kind="danger")
        self.setting_up = False

    # --- The picked day -------------------------------------------------

    def set_day(self, value):
        if value:
            self.pick_day(value)

    def pick_day(self, day):
        self.day = day
        self.day_label = (f"{dates.format(day, 'weekday')}, "
                          f"{dates.format(day, 'long')}")
        self.day_bookings = [b for b in self.bookings
                             if b["date"] <= day and day <= b["end_date"]
                             and b["status"] != "declined"]
        self.day_blocks = [b for b in self.blocks
                           if b["date"] <= day and day <= b["end_date"]]
        self.day_off_hours = f"{dates.weekday(day)}" not in self.work_days

    # --- Working hours --------------------------------------------------

    def set_work_days(self, value):
        self.work_days = value if value else []

    def set_opens(self, value):
        self.opens = value or ""

    def set_closes(self, value):
        self.closes = value or ""

    async def save_hours(self):
        if self.saving_hours or self.cal_table == "":
            return
        if len(self.work_days) == 0:
            toast("Pick at least one working day.", kind="warning")
            return
        if self.opens == "" or self.closes == "" or self.opens >= self.closes:
            toast("The closing time must come after the opening time.",
                  kind="warning")
            return
        self.saving_hours = True
        data = {"kind": "hours",
                "days": ",".join([d for d in ["1", "2", "3", "4", "5", "6",
                                              "7"] if d in self.work_days]),
                "opens": self.opens, "closes": self.closes}
        try:
            if self.hours_id != 0:
                await workpeg.update_row(self.cal_table, self.hours_id,
                                         {"data": data})
            else:
                made = await workpeg.add_row(self.cal_table,
                                             {"data": data, "position": 1000})
                self.hours_id = made["id"]
            toast("Working hours saved", kind="success")
            self.pick_day(self.day)
        except Exception as e:
            toast(e.message, kind="danger")
            await self.load()          # show what the server holds
        self.saving_hours = False

    # --- Time off -------------------------------------------------------

    def open_block(self):
        self.b_from = self.day
        self.b_to = self.day
        self.b_all_day = True
        self.b_note = ""
        self.blocking = True

    def close_block(self):
        self.blocking = False

    def set_b_from(self, value):
        self.b_from = value or ""
        if self.b_to == "" or self.b_to < self.b_from:
            self.b_to = self.b_from

    def set_b_to(self, value):
        self.b_to = value or ""

    def set_b_all_day(self, value):
        self.b_all_day = value

    def set_b_start(self, value):
        self.b_start = value or ""

    def set_b_end(self, value):
        self.b_end = value or ""

    def set_b_note(self, value):
        self.b_note = value

    async def save_block(self):
        if self.saving_block or self.cal_table == "":
            return
        if self.b_from == "" or self.b_to == "" or self.b_to < self.b_from:
            toast("The last day must be on or after the first day.",
                  kind="warning")
            return
        if dates.days_between(self.b_from, self.b_to) > 365:
            toast("Time off can last a year at most.", kind="warning")
            return
        if not self.b_all_day and (self.b_start == "" or self.b_end == ""
                                   or self.b_start >= self.b_end):
            toast("The end time must come after the start time.",
                  kind="warning")
            return
        self.saving_block = True
        data = {"kind": "block", "date": self.b_from, "end_date": self.b_to,
                "all_day": self.b_all_day, "note": self.b_note.strip()}
        if not self.b_all_day:
            data["from_time"] = self.b_start
            data["to_time"] = self.b_end
        try:
            top = await workpeg.get_rows(self.cal_table, limit=1)
            position = top[0]["position"] + 1000 if len(top) > 0 else 2000
            await workpeg.add_row(self.cal_table,
                                  {"data": data, "position": position})
            self.blocking = False
            toast("Time off saved", kind="success")
            await self.load()
        except Exception as e:
            toast(e.message, kind="danger")
        self.saving_block = False

    # --- Bookings -------------------------------------------------------

    def set_tab(self, value):
        self.tab = value

    def set_filter(self, value):
        self.status_filter = value or "pending"
        self.filter_bookings()

    def filter_bookings(self):
        if self.status_filter == "all":
            self.shown = [b for b in self.bookings]
        else:
            self.shown = [b for b in self.bookings
                          if b["status"] == self.status_filter]

    def open_detail(self, booking_id):
        found = next((b for b in self.bookings if b["id"] == booking_id),
                     None)
        if found is not None:
            self.detail = found
            self.showing = True

    def close_detail(self):
        self.showing = False

    async def set_status(self, booking_id, status):
        if self.acting or self.book_table == "":
            return
        self.acting = True
        try:
            row = await workpeg.get_row(self.book_table, booking_id)
            if status == "confirmed" and self.clashes(row):
                toast("Another confirmed booking already takes this time. "
                      "Decline one of them first.", kind="warning")
            else:
                # update_row replaces data whole: copy every column.
                data = {}
                for key in row["data"]:
                    data[key] = row["data"][key]
                data["status"] = status
                await workpeg.update_row(self.book_table, booking_id,
                                         {"data": data})
                self.showing = False
                toast("Booking confirmed" if status == "confirmed"
                      else "Booking declined", kind="success")
            await self.load()
        except Exception as e:
            toast(e.message, kind="danger")
            await self.load()
        self.acting = False

    def clashes(self, row):
        starts = row["data"]["starts"]
        ends = row["data"]["ends"]
        return any(b["id"] != row["id"] and b["status"] == "confirmed"
                   and b["starts"] < ends and starts < b["ends"]
                   for b in self.bookings)

    # --- Deleting (asks first) ------------------------------------------

    def ask_delete_booking(self, booking_id):
        found = next((b for b in self.bookings if b["id"] == booking_id),
                     None)
        if found is not None:
            self.confirm_kind = "booking"
            self.confirm_id = booking_id
            self.confirm_text = (f"The booking of {found['name']} for "
                                 f"{found['tour']} will be removed for "
                                 f"good. Decline it instead to keep a "
                                 f"record.")
            self.showing = False
            self.confirming = True

    def ask_delete_block(self, block_id):
        found = next((b for b in self.blocks if b["id"] == block_id), None)
        if found is not None:
            self.confirm_kind = "block"
            self.confirm_id = block_id
            self.confirm_text = (f"Time off on {found['label']} will be "
                                 f"removed, and travellers can book it "
                                 f"again.")
            self.confirming = True

    def cancel_delete(self):
        self.confirming = False

    async def delete_confirmed(self):
        if self.acting:
            return
        self.acting = True
        table = (self.book_table if self.confirm_kind == "booking"
                 else self.cal_table)
        try:
            await workpeg.delete_row(table, self.confirm_id)
            self.confirming = False
            toast("Deleted", kind="success")
            await self.load()
        except Exception as e:
            toast(e.message, kind="danger")
        self.acting = False

    # --- Drawing --------------------------------------------------------

    def build(self):
        return Padding(
            ConstrainedBox(
                Column(
                    PageHeader(
                        "Calendar & bookings",
                        "When you work, your time off, and the tours "
                        "travellers ask to book.",
                        Text("", visible=False),
                    ),
                    self.body(),
                    gap=24,
                ),
                max_width=880,
            ),
            all=24,
        )

    def body(self):
        if self.loading:
            return LoadingState("Loading your calendar...")
        elif self.error != "":
            return ErrorState(
                self.error,
                Button("Try again", variant="outline-gray", icon="refresh",
                       on_click=self.retry),
            )
        elif self.needs_setup and self.setting_up:
            return EmptyState(
                "calendar", "Setting up your calendar",
                "Preparing the calendar and the bookings list.",
                Button("Setting up...", disabled=True),
            )
        elif self.needs_setup:
            return EmptyState(
                "calendar", "Take bookings from your itineraries",
                "Set up a calendar of when you work and a list of the "
                "bookings travellers send. It is not set up in this "
                "business yet, or you cannot see it.",
                Button("Set up calendar and bookings", icon="plus",
                       on_click=self.set_up),
            )
        else:
            return Column(
                Text(f"Showing the first {LIMIT} entries of each list.",
                     variant="caption", visible=self.capped),
                Tabs(
                    Tab("Calendar", self.calendar_tab(), icon="calendar"),
                    Tab("Bookings", self.bookings_tab(), icon="list-check"),
                    value=self.tab, on_change=self.set_tab,
                ),
                Modal(self.detail_body(), open=self.showing,
                      on_close=self.close_detail, title="Booking"),
                Modal(self.block_form(), open=self.blocking,
                      on_close=self.close_block, title="Time off"),
                Modal(
                    Column(
                        Text(self.confirm_text),
                        Row(
                            Spacer(),
                            Button("Cancel", variant="outline-gray",
                                   on_click=self.cancel_delete),
                            self.delete_button(),
                            gap=8,
                        ),
                        gap=24,
                    ),
                    open=self.confirming, on_close=self.cancel_delete,
                    title="Delete?",
                ),
                gap=16,
            )

    # Calendar tab

    def calendar_tab(self):
        return Column(
            Wrap(
                Column(
                    CalendarDatePicker(
                        value=self.day, on_change=self.set_day,
                        day_builder=self.day_cell,
                        label="Pick a day to see its bookings",
                    ),
                    self.legend(),
                    gap=8,
                ),
                Container(self.day_panel(), variant="card", padding=24,
                          width=380, style={"@compact": {"width": "100%"}}),
                spacing=24, run_spacing=24,
            ),
            Container(self.hours_card(), variant="card", padding=24),
            gap=24,
        )

    # A day of the month: its number, tinted red on a whole day off, over
    # a row of dots: green for a confirmed booking, orange for a pending
    # one (the colours of the Bookings tab's tags), grey for some hours
    # off. The row keeps its height when empty, so the numbers line up.

    def day_cell(self, day):
        return Column(
            self.day_number(day),
            Row(
                Dot(color="var(--color-success-text)",
                    style={"width": "6px", "height": "6px"},
                    visible="c" in self.day_marks.get(day["date"], "")),
                Dot(color="var(--color-warning-text)",
                    style={"width": "6px", "height": "6px"},
                    visible="p" in self.day_marks.get(day["date"], "")),
                Dot(color="var(--color-icon-tertiary)",
                    style={"width": "6px", "height": "6px"},
                    visible=self.time_off.get(day["date"], "") == "part"),
                gap=2,
            ),
            gap=2, align="center",
        )

    def day_number(self, day):
        if self.time_off.get(day["date"], "") == "all":
            return Container(
                Text(day["label"], tone="danger", weight="semibold"),
                style={"background": "var(--color-critical-bg)",
                       "borderRadius": "999px",
                       "padding": "0 var(--space-xs)"},
            )
        else:
            return Text(day["label"])

    def legend(self):
        return Wrap(
            Row(Dot(color="var(--color-success-text)"),
                Text("Confirmed", variant="caption"), gap=4,
                align="center"),
            Row(Dot(color="var(--color-warning-text)"),
                Text("Pending", variant="caption"), gap=4, align="center"),
            Row(Container(Text("12", variant="caption", tone="danger"),
                          style={"background": "var(--color-critical-bg)",
                                 "borderRadius": "999px",
                                 "padding": "0 var(--space-xs)"}),
                Text("Day off", variant="caption"), gap=4, align="center"),
            Row(Dot(color="var(--color-icon-tertiary)"),
                Text("Some hours off", variant="caption"), gap=4,
                align="center"),
            spacing=16, run_spacing=8,
        )

    def hours_card(self):
        return Column(
            Text("Working hours", variant="heading"),
            Text("Travellers can only book tours that fit inside these "
                 "hours, on these days.", variant="muted"),
            ToggleGroup(
                ToggleButton(Text("Mon"), value="1"),
                ToggleButton(Text("Tue"), value="2"),
                ToggleButton(Text("Wed"), value="3"),
                ToggleButton(Text("Thu"), value="4"),
                ToggleButton(Text("Fri"), value="5"),
                ToggleButton(Text("Sat"), value="6"),
                ToggleButton(Text("Sun"), value="7"),
                value=self.work_days, on_change=self.set_work_days,
                multiple=True, allow_empty=True, label="Working days",
                size="sm",
            ),
            Wrap(
                TimeInput(value=self.opens, on_change=self.set_opens,
                          label="Opens", minute_interval=15, use_24h_format=True),
                TimeInput(value=self.closes, on_change=self.set_closes,
                          label="Closes", minute_interval=15, use_24h_format=True),
                spacing=16, run_spacing=16,
            ),
            Row(Spacer(), self.hours_button()),
            gap=16,
        )

    def hours_button(self):
        if self.saving_hours:
            return Button("Saving...", disabled=True)
        else:
            return Button("Save working hours", icon="check",
                          on_click=self.save_hours)

    def day_panel(self):
        return Column(
            Text(self.day_label, variant="heading"),
            Tag("Not a working day", tone="neutral", icon="moon",
                visible=self.day_off_hours),
            Text("Nothing booked, and no time off.", variant="muted",
                 visible=len(self.day_bookings) == 0
                 and len(self.day_blocks) == 0),
            *[self.day_booking(b) for b in self.day_bookings],
            *[self.day_block(b) for b in self.day_blocks],
            Button("Add time off", variant="outline-gray",
                   icon="calendar-off", on_click=self.open_block),
            gap=16, align="stretch",
        )

    def day_booking(self, b):
        return Row(
            Expanded(Column(
                Text(b["tour"], weight="semibold"),
                Text(f"{b['when']} · {b['name']}", variant="caption"),
                gap=4,
            )),
            self.status_tag(b),
            Button("", icon="chevron-right", variant="ghost-gray",
                   aria_label="Open the booking",
                   on_click=lambda: self.open_detail(b["id"])),
            align="center", gap=8, key=f"day-booking-{b['id']}",
        )

    def day_block(self, b):
        return Row(
            Icon("calendar-off", size=20),
            Expanded(Column(
                Text("Time off", weight="semibold"),
                Text(b["label"], variant="caption"),
                Text(b["note"], variant="caption", visible=b["note"] != ""),
                gap=4,
            )),
            Button("", icon="trash", variant="ghost-gray", error=True,
                   aria_label="Remove this time off",
                   on_click=lambda: self.ask_delete_block(b["id"])),
            align="center", gap=8, key=f"day-block-{b['id']}",
        )

    def block_form(self):
        return Column(
            Wrap(
                DateInput(value=self.b_from, on_change=self.set_b_from,
                          label="First day"),
                DateInput(value=self.b_to, on_change=self.set_b_to,
                          label="Last day"),
                spacing=16, run_spacing=16,
            ),
            Switch(checked=self.b_all_day, on_change=self.set_b_all_day,
                   label="All day",
                   description="Turn off to block only some hours on "
                               "these days."),
            self.block_times(),
            Input(TextInput(value=self.b_note, on_change=self.set_b_note,
                            placeholder="e.g. Family holiday"),
                  label="Note (only you see it)"),
            Row(
                Spacer(),
                Button("Cancel", variant="outline-gray",
                       on_click=self.close_block),
                self.block_button(),
                gap=8,
            ),
            gap=16,
        )

    def block_times(self):
        if self.b_all_day:
            return Text("", visible=False)
        else:
            return Wrap(
                TimeInput(value=self.b_start, on_change=self.set_b_start,
                          label="From", minute_interval=15, use_24h_format=True),
                TimeInput(value=self.b_end, on_change=self.set_b_end,
                          label="Until", minute_interval=15, use_24h_format=True),
                spacing=16, run_spacing=16,
            )

    def block_button(self):
        if self.saving_block:
            return Button("Saving...", disabled=True)
        else:
            return Button("Save time off", icon="check",
                          on_click=self.save_block)

    # Bookings tab

    def bookings_tab(self):
        return Column(
            ToggleGroup(
                ToggleButton(Text(f"Pending ({self.pending_count})"),
                             value="pending"),
                ToggleButton(Text(f"Confirmed ({self.confirmed_count})"),
                             value="confirmed"),
                ToggleButton(Text(f"Declined ({self.declined_count})"),
                             value="declined"),
                ToggleButton(Text("All"), value="all"),
                value=self.status_filter, on_change=self.set_filter,
                label="Show bookings", size="sm",
            ),
            self.booking_list(),
            gap=16,
        )

    def booking_list(self):
        if len(self.bookings) == 0:
            return EmptyState(
                "calendar-event", "No bookings yet",
                "When a traveller books one of your itineraries from its "
                "shared page, the request appears here for you to confirm.",
                Text("", visible=False),
            )
        elif len(self.shown) == 0:
            return Text("No bookings with this status.", variant="muted")
        else:
            return Column(*[self.booking_card(b) for b in self.shown],
                          gap=16)

    def booking_card(self, b):
        return Container(
            Row(
                Expanded(Column(
                    Text(b["tour"], variant="heading"),
                    Text(b["when"]),
                    Text(f"{b['name']} · {b['people_label']}",
                         variant="muted"),
                    gap=4,
                )),
                self.status_tag(b),
                Button("Details", variant="outline-gray",
                       icon="chevron-right", icon_position="right",
                       on_click=lambda: self.open_detail(b["id"])),
                align="center", gap=16,
            ),
            variant="card", padding=16, key=f"booking-{b['id']}",
        )

    def status_tag(self, b):
        if b["status"] == "confirmed":
            return Tag("Confirmed", tone="success", dot=True)
        elif b["status"] == "declined":
            return Tag("Declined", tone="neutral", dot=True)
        else:
            return Tag("Pending", tone="warning", dot=True)

    def detail_body(self):
        return Column(
            Row(
                Expanded(Text(self.detail.get("tour", ""),
                              variant="heading")),
                self.status_tag(self.detail),
                align="center", gap=8,
            ),
            Text(self.detail.get("when", "")),
            Container(
                Column(
                    Text("Traveller", variant="label"),
                    Text(self.detail.get("name", ""), weight="semibold"),
                    Text(self.detail.get("people_label", "")),
                    Link(self.detail.get("phone", ""),
                         href=self.detail.get("phone_href", ""),
                         icon="phone",
                         visible=self.detail.get("phone_href", "") != ""),
                    Link(self.detail.get("email", ""),
                         href=self.detail.get("email_href", ""), icon="mail",
                         visible=self.detail.get("email_href", "") != ""),
                    Tag("Signed in when booking", tone="info",
                        icon="user-check",
                        visible=self.detail.get("account", "") != ""),
                    gap=8, align="start",
                ),
                variant="card", padding=16,
            ),
            Column(
                Text("Message", variant="label"),
                Text(self.detail.get("message", "")),
                gap=4,
                visible=self.detail.get("message", "") != "",
            ),
            Text(f"Requested {self.detail.get('requested', '')}",
                 variant="caption"),
            self.detail_actions(),
            gap=16,
        )

    def detail_actions(self):
        if self.acting:
            return Row(Spacer(), Button("Saving...", disabled=True))
        elif self.detail.get("status", "") == "pending":
            return Wrap(
                Button("Confirm", icon="check",
                       on_click=lambda: self.set_status(
                           self.detail["id"], "confirmed")),
                Button("Decline", variant="outline-gray", icon="x",
                       on_click=lambda: self.set_status(
                           self.detail["id"], "declined")),
                Button("Delete", variant="ghost-gray", icon="trash",
                       error=True,
                       on_click=lambda: self.ask_delete_booking(
                           self.detail["id"])),
                spacing=8, run_spacing=8,
            )
        elif self.detail.get("status", "") == "confirmed":
            return Wrap(
                Button("Decline", variant="outline-gray", icon="x",
                       on_click=lambda: self.set_status(
                           self.detail["id"], "declined")),
                Button("Delete", variant="ghost-gray", icon="trash",
                       error=True,
                       on_click=lambda: self.ask_delete_booking(
                           self.detail["id"])),
                spacing=8, run_spacing=8,
            )
        else:
            return Wrap(
                Button("Confirm after all", variant="outline-gray",
                       icon="check",
                       on_click=lambda: self.set_status(
                           self.detail["id"], "confirmed")),
                Button("Delete", variant="ghost-gray", icon="trash",
                       error=True,
                       on_click=lambda: self.ask_delete_booking(
                           self.detail["id"])),
                spacing=8, run_spacing=8,
            )

    def delete_button(self):
        if self.acting:
            return Button("Deleting...", error=True, disabled=True)
        else:
            return Button("Delete", error=True, icon="trash",
                          on_click=self.delete_confirmed)
