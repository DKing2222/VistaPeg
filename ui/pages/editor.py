"""The itinerary editor: one page for /create and /itineraries/[id]/edit.

An itinerary is one row of this business's "vistapeg_itineraries" table. Its
stops live in the row itself, as a JSON list in the "stops" column, so an
itinerary is always saved, cloned and shared as one piece: the Tables API
cannot filter rows, and a separate stops table would mean reading every stop
of every itinerary to show one.
"""
from workpeg.ui import (
    App, State, Padding, Column, Row, Container, ConstrainedBox, Expanded,
    Spacer, Wrap, Text, Icon, Button, Image, Input, TextInput, TextArea, Tag,
    Code, Draggable, DropTarget, Tooltip, Select, SizedBox, Switch, biz_url, copy, json, location, navigate, route, set_title, store, toast,
    workpeg,
)

from components import EmptyState, ErrorState, LoadingState, PageHeader

# The table's own label, used to find it with get_tables(). It is not the
# peg's namespace, which comes from workpeg.json.
TABLE_NAMESPACE = "vistapeg_itineraries"


class EditorPage(App):
    table = State("")          # per page: a table uuid belongs to ONE business
    itinerary_id = State(0)    # 0 while creating a new itinerary
    row = State({})            # the itinerary as the server holds it
    loading = State(True)
    error = State("")
    needs_setup = State(False)
    setting_up = State(False)
    saving = State(False)
    attempted = State(False)   # the guide pressed save once: show the hints
    saved = State(False)       # show the "ready to share" panel
    link = State("")
    title = State("")
    description = State("")
    cover = State("")
    # Each stop: {"key", "title", "description", "media", "kind"}. "key" is
    # only for this page, so a stop keeps its identity while the list is
    # reordered; "kind" ("image", "video", "link" or "none") picks the
    # preview and is worked out whenever the link changes, never in build().
    stops = State([])
    next_key = State(1)
    duration = State("")       # free text: "3 hours", "Half day"
    price = State("")          # as typed; a number once saved
    currency = State("USD")
    loop = State(False)        # a round trip: the tour ends at the first stop
    # Lists made before these tour details existed lack their columns, and
    # the server drops values for columns it does not have. The guide adds
    # them with one button (upgrade), never on page load.
    has_extras = State(True)
    upgrading = State(False)

    async def on_mount(self):
        # route.* is a live read of the URL: capture it before any await.
        rid = route.itinerary_id
        if rid:
            self.itinerary_id = int(rid)
            store.page_title = "Edit itinerary"
            set_title("Edit itinerary")
        else:
            store.page_title = "New itinerary"
            set_title("New itinerary")
        await self.load()

    async def find_table(self):
        tables = await workpeg.get_tables(TABLE_NAMESPACE)
        if len(tables) > 0:
            self.table = tables[0]["uuid"]
            await self.check_extras()
        else:
            self.table = ""
        self.needs_setup = self.table == ""

    async def check_extras(self):
        table = await workpeg.get_table(self.table)
        ids = [c["id"] for c in table.get("columns", [])]
        self.has_extras = ("duration" in ids and "price" in ids
                           and "currency" in ids and "loop" in ids)

    async def load(self):
        try:
            if self.table == "":
                await self.find_table()
            if self.table != "" and self.itinerary_id != 0:
                self.show(await workpeg.get_row(self.table,
                                                self.itinerary_id))
            elif len(self.stops) == 0:
                self.add_stop()
            self.error = ""
        except Exception as e:
            self.error = e.message
        self.loading = False

    def show(self, row):
        self.row = row
        self.title = row["data"]["title"]
        self.description = row["data"].get("description", "")
        self.cover = row["data"].get("cover_url", "")
        self.duration = row["data"].get("duration", "")
        price = row["data"].get("price", None)
        self.price = "" if price is None else f"{price}"
        self.currency = row["data"].get("currency", "") or "USD"
        self.loop = row["data"].get("loop", False) == True
        raw = row["data"].get("stops", "")
        saved = json.loads(raw) if raw else []
        stops = []
        key = 1
        for s in saved:
            media = s.get("media", "")
            stops.append({"key": key, "title": s.get("title", ""),
                          "description": s.get("description", ""),
                          "media": media, "kind": self.kind_of(media)})
            key += 1
        self.stops = stops
        self.next_key = key
        if len(stops) == 0:
            self.add_stop()

    async def retry(self):
        self.loading = True
        await self.load()

    async def set_up(self):
        if self.setting_up or not self.needs_setup:
            return
        self.setting_up = True
        try:
            made = await workpeg.create_table({
                "name": "VistaPeg itineraries",
                "namespace": TABLE_NAMESPACE,
                "permission": "760",
                "columns": [
                    {"id": "title", "name": "Title", "type": "text",
                     "position": 1000, "required": True},
                    {"id": "description", "name": "Description",
                     "type": "text", "position": 2000},
                    {"id": "cover_url", "name": "Cover photo (URL)",
                     "type": "text", "position": 3000},
                    {"id": "stops", "name": "Stops (JSON list)",
                     "type": "text", "position": 4000},
                    {"id": "duration", "name": "Duration", "type": "text",
                     "position": 5000},
                    {"id": "price", "name": "Price", "type": "number",
                     "position": 6000,
                     "options": {"min": 0, "decimal_places": 2}},
                    {"id": "currency", "name": "Currency",
                     "type": "currency", "position": 7000},
                    {"id": "loop", "name": "Round trip", "type": "boolean",
                     "position": 8000},
                ],
            })
            self.table = made["uuid"]
            self.needs_setup = False
            self.has_extras = True
        except Exception as e:
            await self.find_table()        # someone else may have made it
            if self.table == "":
                toast(e.message, kind="danger")
        self.setting_up = False

    async def upgrade(self):
        """Add the tour detail columns an older list is missing.

        They are duration, price, currency and loop (round trip).

        Every column the table already has is sent back unchanged, so no
        itinerary loses anything; the new ones are added after them. The
        table is read again afterwards to confirm the server kept them.
        """
        if self.upgrading or self.table == "" or self.has_extras:
            return
        self.upgrading = True
        try:
            table = await workpeg.get_table(self.table)
            columns = [c for c in table.get("columns", [])]
            ids = [c["id"] for c in columns]
            if "duration" not in ids:
                columns.append({"id": "duration", "name": "Duration",
                                "type": "text", "position": 5000})
            if "price" not in ids:
                columns.append({"id": "price", "name": "Price",
                                "type": "number", "position": 6000,
                                "options": {"min": 0,
                                            "decimal_places": 2}})
            if "currency" not in ids:
                columns.append({"id": "currency", "name": "Currency",
                                "type": "currency", "position": 7000})
            if "loop" not in ids:
                columns.append({"id": "loop", "name": "Round trip",
                                "type": "boolean", "position": 8000})
            await workpeg.update_table(self.table, {"columns": columns})
            await self.check_extras()
            if self.has_extras:
                toast("Tour details are ready", kind="success")
            else:
                toast("Workpeg did not add the new columns. Nothing else "
                      "changed.", kind="warning")
        except Exception as e:
            toast(e.message, kind="danger")
        self.upgrading = False

    # --- The itinerary's own fields -------------------------------------

    def set_duration(self, value):
        self.duration = value

    def set_price(self, value):
        self.price = value.strip()

    def set_currency(self, value):
        self.currency = value

    def set_loop(self, value):
        self.loop = value

    def set_title_value(self, value):
        self.title = value

    def set_description(self, value):
        self.description = value

    def set_cover(self, value):
        self.cover = value.strip()

    # --- Stops ----------------------------------------------------------

    def add_stop(self):
        stops = [s for s in self.stops]
        stops.append({"key": self.next_key, "title": "", "description": "",
                      "media": "", "kind": "none"})
        self.stops = stops
        self.next_key += 1

    def remove_stop(self, key):
        self.stops = [s for s in self.stops if s["key"] != key]

    def set_stop(self, key, field, value):
        stops = []
        for s in self.stops:
            if s["key"] == key:
                item = {"key": s["key"], "title": s["title"],
                        "description": s["description"],
                        "media": s["media"], "kind": s["kind"]}
                item[field] = value
                if field == "media":
                    item["kind"] = self.kind_of(value.strip())
                stops.append(item)
            else:
                stops.append(s)
        self.stops = stops

    def move_stop(self, index, step):
        other = index + step
        if other < 0 or other >= len(self.stops):
            return
        stops = [s for s in self.stops]
        moved = stops[index]
        stops[index] = stops[other]
        stops[other] = moved
        self.stops = stops

    def drop_stop(self, payload, target_key):
        """A stop dragged by its handle was dropped on another stop's card.

        The payload is the dragged stop's key, as text. The dragged stop
        takes the target's place, and the stops between shift by one, so
        dropping on a later stop moves it down and on an earlier one up.
        """
        if payload == "":
            return
        moved_key = int(payload)
        if moved_key == target_key:
            return
        moved = next((s for s in self.stops if s["key"] == moved_key), None)
        if moved is None:
            return
        target_index = next((i for i in range(len(self.stops))
                             if self.stops[i]["key"] == target_key), -1)
        if target_index < 0:
            return
        rest = [s for s in self.stops if s["key"] != moved_key]
        stops = []
        for i in range(len(rest)):
            if i == target_index:
                stops.append(moved)
            stops.append(rest[i])
        if target_index >= len(rest):
            stops.append(moved)
        self.stops = stops

    def kind_of(self, media):
        """How a stop's link is shown; the same rule as pages/view.py."""
        low = media.lower()
        if media == "" or low[:8] != "https://":
            return "none"
        elif ".mp4" in low or ".webm" in low or ".mov" in low:
            return "video"
        elif ("youtube.com" in low or "youtu.be" in low
              or "vimeo.com" in low or "tiktok.com" in low
              or "instagram.com" in low or "facebook.com" in low):
            return "link"
        else:
            return "image"

    # --- Checks and saving ----------------------------------------------

    def is_link(self, value):
        return value == "" or value[:8] == "https://"

    def problem(self):
        """The first thing that stops a save, in words, or ""."""
        if self.title.strip() == "":
            return "Give your itinerary a title."
        if not self.is_link(self.cover):
            return "The cover photo link must start with https://"
        if self.price != "" and (
                not all(ch in "0123456789." for ch in self.price)
                or len([ch for ch in self.price if ch == "."]) > 1
                or self.price == "."):
            return "Write the price with digits only, like 25 or 12.50."
        if len(self.stops) == 0:
            return "Add at least one stop."
        number = 1
        for s in self.stops:
            if s["title"].strip() == "":
                return f"Stop {number} needs a title."
            if not self.is_link(s["media"].strip()):
                return f"The link of stop {number} must start with https://"
            number += 1
        return ""

    async def save(self):
        if self.saving or self.table == "":
            return
        self.attempted = True
        reason = self.problem()
        if reason != "":
            toast(reason, kind="warning")
            return
        self.saving = True
        stops = [{"title": s["title"].strip(),
                  "description": s["description"].strip(),
                  "media": s["media"].strip()} for s in self.stops]
        # update_row replaces `data` whole, so copy every column the row
        # has (including ones this page does not know) and change yours.
        data = {}
        if self.itinerary_id != 0:
            for key in self.row["data"]:
                # This page owns the tour details once their columns
                # exist: a cleared field must stay cleared.
                if not (self.has_extras
                        and key in ["duration", "price", "currency",
                                    "loop"]):
                    data[key] = self.row["data"][key]
        data["title"] = self.title.strip()
        data["description"] = self.description.strip()
        data["cover_url"] = self.cover
        data["stops"] = json.dumps(stops)
        if self.has_extras:
            if self.duration.strip() != "":
                data["duration"] = self.duration.strip()
            if self.price != "":
                data["price"] = float(self.price)
                data["currency"] = self.currency
            data["loop"] = self.loop
        try:
            if self.itinerary_id != 0:
                self.row = await workpeg.update_row(
                    self.table, self.itinerary_id, {"data": data})
            else:
                # Rows arrive highest position first; put the new one on top.
                top = await workpeg.get_rows(self.table, limit=1)
                position = top[0]["position"] + 1000 if len(top) > 0 else 1000
                made = await workpeg.add_row(
                    self.table, {"data": data, "position": position})
                self.row = made
                self.itinerary_id = made["id"]
                # From now on this page edits the itinerary it just made.
                store.page_title = "Edit itinerary"
                set_title("Edit itinerary")
            self.link = location.origin + biz_url(
                f"/view/{self.itinerary_id}")
            self.saved = True
            toast("Itinerary saved", kind="success")
        except Exception as e:
            toast(e.message, kind="danger")
        self.saving = False

    def copy_link(self):
        copy(self.link)
        toast("Link copied!", kind="success")

    def open_preview(self):
        navigate(biz_url(f"/view/{self.itinerary_id}"))

    def keep_editing(self):
        self.saved = False
        store.page_title = "Edit itinerary"
        set_title("Edit itinerary")

    def back(self):
        navigate(biz_url("/"))

    # --- Drawing --------------------------------------------------------

    def build(self):
        return Padding(
            ConstrainedBox(
                Column(
                    PageHeader(
                        self.heading(),
                        "A title, a short story and the stops of your tour.",
                        Button("My itineraries", variant="ghost-gray",
                               icon="arrow-left", on_click=self.back),
                    ),
                    self.body(),
                    gap=24,
                ),
                max_width=720,
            ),
            all=24,
        )

    def heading(self):
        if self.itinerary_id != 0:
            return "Edit itinerary"
        else:
            return "New itinerary"

    def body(self):
        if self.loading:
            return LoadingState("Loading the itinerary...")
        elif self.error != "":
            return ErrorState(
                self.error,
                Button("Try again", variant="outline-gray", icon="refresh",
                       on_click=self.retry),
            )
        elif self.needs_setup and self.setting_up:
            return EmptyState(
                "route", "Setting up your itineraries",
                "Preparing the itinerary list for this business.",
                Button("Setting up...", disabled=True),
            )
        elif self.needs_setup:
            return EmptyState(
                "route", "Itineraries are not set up here yet",
                "They are not set up in this business, or you cannot see "
                "them.",
                Button("Set up itineraries", icon="plus",
                       on_click=self.set_up),
            )
        elif self.saved:
            return self.ready_panel()
        else:
            return self.form()

    def ready_panel(self):
        return Container(
            Column(
                Row(
                    Tag("Ready to share", tone="success", dot=True),
                    align="center",
                ),
                Text(self.title, variant="heading"),
                Text("Send this link to your travellers. It opens the "
                     "itinerary with your contact button.", variant="muted"),
                Code(self.link),
                Wrap(
                    Button("Copy link", icon="copy", on_click=self.copy_link),
                    Button("Open preview", variant="outline-gray",
                           icon="eye", on_click=self.open_preview),
                    Button("Keep editing", variant="ghost-gray",
                           icon="pencil", on_click=self.keep_editing),
                    spacing=8, run_spacing=8,
                ),
                gap=16,
            ),
            variant="card", padding=24,
        )

    def form(self):
        return Column(
            Container(
                Column(
                    Text("The tour", variant="heading"),
                    self.title_field(),
                    Input(TextArea(value=self.description,
                                   on_change=self.set_description, rows=4,
                                   placeholder="What makes this tour "
                                               "special?"),
                          label="Description"),
                    Input(TextInput(value=self.cover,
                                    on_change=self.set_cover, type="url",
                                    placeholder="https://example.com/"
                                                "cover.jpg"),
                          label="Cover photo (image link)",
                          hint="Shown at the top of the shared page."),
                    Image(self.cover, alt="Cover photo preview", height=180,
                          radius=8,
                          visible=self.cover[:8] == "https://"),
                    self.extras(),
                    gap=16,
                ),
                variant="card", padding=24,
            ),
            Row(
                Expanded(Column(
                    Text("Stops", variant="heading"),
                    Text("In the order travellers visit them.",
                         variant="muted"),
                    gap=4,
                )),
                Button("Add a stop", variant="outline-gray", icon="plus",
                       on_click=self.add_stop),
                align="center", gap=16,
            ),
            *[self.stop_card(i) for i in range(len(self.stops))],
            Row(
                Spacer(),
                self.save_button(),
            ),
            gap=24,
        )

    def title_field(self):
        if self.attempted and self.title.strip() == "":
            return Input(TextInput(value=self.title,
                                   on_change=self.set_title_value,
                                   placeholder="e.g. Old town walking tour"),
                         label="Title", message="Give your itinerary a title.",
                         status="error")
        else:
            return Input(TextInput(value=self.title,
                                   on_change=self.set_title_value,
                                   placeholder="e.g. Old town walking tour"),
                         label="Title")

    def extras(self):
        if self.has_extras:
            return Column(
                Input(TextInput(value=self.duration,
                                on_change=self.set_duration,
                                placeholder="e.g. 3 hours, Half day"),
                      label="Duration"),
                Row(
                    Expanded(
                        Input(TextInput(value=self.price,
                                        on_change=self.set_price,
                                        placeholder="e.g. 25"),
                              label="Price per person",
                              hint="Leave empty to hide it; 0 shows "
                                   "\"Free\"."),
                    ),
                    SizedBox(
                        Select(options=["USD", "EUR", "GBP", "CDF", "RWF",
                                        "UGX", "KES", "TZS"],
                               value=self.currency,
                               on_change=self.set_currency,
                               label="Currency"),
                        width=120,
                    ),
                    gap=16, align="start",
                ),
                Switch(checked=self.loop, on_change=self.set_loop,
                       label="Round trip",
                       description="The tour ends back at the first stop. "
                                   "The route map then draws a closed "
                                   "loop."),
                gap=16,
            )
        else:
            return Column(
                Text("Tour details", weight="semibold"),
                Text("Your itinerary list was made before some tour "
                     "details existed (duration, price, round trip). Add "
                     "them once; every itinerary keeps what it has.",
                     variant="muted"),
                self.upgrade_button(),
                gap=8, align="start",
            )

    def upgrade_button(self):
        if self.upgrading:
            return Button("Adding...", variant="outline-gray", disabled=True)
        else:
            return Button("Add tour details", variant="outline-gray",
                          icon="plus", on_click=self.upgrade)

    def stop_card(self, i):
        # The whole card takes a drop; only the grip starts a drag, so text
        # in the fields can still be selected. The arrows stay for phones,
        # where dragging is not always offered, and for the keyboard.
        return DropTarget(
            Container(
                Column(
                    Row(
                        Draggable(
                            Tooltip(Icon("grip-vertical", size=20,
                                         style={"cursor": "grab"}),
                                    text="Drag to reorder"),
                            data=f"{self.stops[i]['key']}",
                        ),
                        Expanded(Text(f"Stop {i + 1}", variant="label")),
                        Button("", icon="arrow-up", variant="ghost-gray",
                               size="sm", aria_label="Move stop up",
                               on_click=lambda: self.move_stop(i, -1)),
                        Button("", icon="arrow-down", variant="ghost-gray",
                               size="sm", aria_label="Move stop down",
                               on_click=lambda: self.move_stop(i, 1)),
                        Button("", icon="trash", variant="ghost-gray", size="sm",
                               error=True, aria_label="Remove stop",
                               on_click=lambda: self.remove_stop(
                                   self.stops[i]["key"])),
                        align="center", gap=4,
                    ),
                    Input(TextInput(value=self.stops[i]["title"],
                                    on_change=lambda v: self.set_stop(
                                        self.stops[i]["key"], "title", v),
                                    placeholder="e.g. The old harbour"),
                          label="Title"),
                    Input(TextArea(value=self.stops[i]["description"],
                                   on_change=lambda v: self.set_stop(
                                       self.stops[i]["key"], "description", v),
                                   rows=3,
                                   placeholder="What travellers see and do here."),
                          label="Description"),
                    Input(TextInput(value=self.stops[i]["media"],
                                    on_change=lambda v: self.set_stop(
                                        self.stops[i]["key"], "media", v),
                                    type="url",
                                    placeholder="https://example.com/photo.jpg"),
                          label="Photo or short video (link)",
                          hint="An image link, a video file (.mp4) or a YouTube, "
                               "Vimeo, TikTok or Instagram link."),
                    Image(self.stops[i]["media"], alt=f"Stop {i + 1} photo",
                          height=140, radius=8,
                          visible=self.stops[i]["kind"] == "image"),
                    Tag("Video: plays on the page", tone="info", dot=True,
                        visible=self.stops[i]["kind"] == "video"),
                    Tag("Video link: opens on its own site", tone="info",
                        dot=True, visible=self.stops[i]["kind"] == "link"),
                    gap=16,
                ),
                variant="card", padding=24,
            ),
            on_drop=lambda p: self.drop_stop(p, self.stops[i]["key"]),
            key=f"stop-{self.stops[i]['key']}",
        )

    def save_button(self):
        if self.saving:
            return Button("Saving...", size="lg", disabled=True)
        else:
            return Button("Save and get link", size="lg", icon="link",
                          on_click=self.save)
