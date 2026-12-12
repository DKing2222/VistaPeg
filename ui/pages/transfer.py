"""Import and export: move itineraries between businesses, or keep a copy.

Export turns the chosen itineraries into JSON that the guide copies in one
click. A Workpeg page can only make PDF and image files, so the export goes
through the clipboard: the guide pastes it into a text file ending in .json.

Import reads a .json file the guide chooses (or JSON they paste), checks every
itinerary in it and shows what it found, then adds the good ones as NEW
itineraries. Nothing that already exists is ever changed or replaced.

The file format:

    {
      "format": "vistapeg.itineraries",
      "version": 1,
      "itineraries": [
        {"title", "description", "cover_url",
         "stops": [{"title", "description", "media"}],
         "duration_minutes", "duration", "price", "currency", "loop"}
      ]
    }

Every value from a file is data: it is checked by type and length, links must
start with https://, and it is only ever shown with Text.
"""
from workpeg.ui import (
    App, State, Padding, Column, Row, Container, ConstrainedBox, Expanded,
    Spacer, Text, Icon, Button, Tag, Tabs, Tab, Checkbox, Code, Divider,
    FileUpload, Input, TextArea, binary, biz_url, codec, copy, json,
    navigate, set_title, store, toast, workpeg,
)

from components import EmptyState, ErrorState, LoadingState, PageHeader

# The same table label the editor uses (pages/editor.py).
TABLE_NAMESPACE = "vistapeg_itineraries"
FORMAT = "vistapeg.itineraries"
VERSION = 1
READ_LIMIT = 500        # itineraries read for an export
MAX_IMPORT = 100        # itineraries taken from one file
MAX_STOPS = 100         # stops in one itinerary
MAX_TITLE = 200         # characters in a title
MAX_TEXT = 5000         # characters in a description
MAX_LINK = 2000         # characters in a link
MAX_MINUTES = 20160     # 14 days, the editor's longest tour


class TransferPage(App):
    table = State("")          # per page: a table uuid belongs to ONE business
    rows = State([])
    # One entry per itinerary: {"id", "title", "stops" (a label)}
    items = State([])
    selected = State([])       # ids of the itineraries to export
    capped = State(False)      # the read came back full
    loading = State(True)
    error = State("")
    tab = State(0)
    export_text = State("")
    # The list has the duration, price and round trip columns. An older one
    # does not, and Workpeg drops what has no column, so Import says so
    # first. True when there is no list yet: Import makes a complete one.
    has_extras = State(True)

    import_text = State("")
    file_name = State("")
    reading = State(False)     # a chosen file is being read
    checked = State(False)     # the text was checked, and found is current
    parse_error = State("")
    # One entry per itinerary in the file:
    # {"n", "title", "stops" (a label), "ok", "reason", "data"}
    found = State([])
    ready = State(0)           # how many of found can be imported
    importing = State(False)

    async def on_mount(self):
        store.page_title = "Import & export"
        set_title("Import & export")
        await self.load()

    async def find_table(self):
        tables = await workpeg.get_tables(TABLE_NAMESPACE)
        self.table = tables[0]["uuid"] if len(tables) > 0 else ""

    async def load(self):
        try:
            if self.table == "":
                await self.find_table()
            if self.table != "":
                table = await workpeg.get_table(self.table)
                ids = [c["id"] for c in table.get("columns", [])]
                self.has_extras = all(c in ids for c in [
                    "duration", "duration_minutes", "price", "currency",
                    "loop"])
                rows = await workpeg.get_rows(self.table, limit=READ_LIMIT)
                self.rows = rows
                self.capped = len(rows) == READ_LIMIT
                items = []
                for r in rows:
                    stops = self.stops_of(r["data"].get("stops", ""))
                    items.append({
                        "id": r["id"],
                        "title": r["data"]["title"],
                        "stops": self.stops_label(len(stops)),
                    })
                self.items = items
                self.selected = [i["id"] for i in items]
                self.make_export()
            self.error = ""
        except Exception as e:
            self.error = e.message
        self.loading = False

    async def retry(self):
        self.loading = True
        await self.load()

    def set_tab(self, value):
        self.tab = value

    def stops_of(self, raw):
        """The stops a row keeps as JSON text, or [] when unreadable."""
        if not raw:
            return []
        try:
            stops = json.loads(raw)
            return stops if self.is_list(stops) else []
        except Exception as e:
            return []

    def stops_label(self, count):
        return "1 stop" if count == 1 else f"{count} stops"

    # --- Export ---------------------------------------------------------

    def toggle(self, row_id, value):
        if value:
            if row_id not in self.selected:
                self.selected = self.selected + [row_id]
        else:
            self.selected = [i for i in self.selected if i != row_id]
        self.make_export()

    def select_all(self):
        self.selected = [i["id"] for i in self.items]
        self.make_export()

    def select_none(self):
        self.selected = []
        self.make_export()

    def make_export(self):
        """The chosen itineraries as JSON, one itinerary per line, so the
        file stays readable and a change shows clearly in a diff."""
        lines = []
        for r in self.rows:
            if r["id"] in self.selected:
                lines.append("    " + json.dumps(self.export_one(r["data"])))
        if len(lines) == 0:
            self.export_text = ""
            return
        self.export_text = (
            "{\n"
            f"  \"format\": \"{FORMAT}\",\n"
            f"  \"version\": {VERSION},\n"
            "  \"itineraries\": [\n"
            + ",\n".join(lines)
            + "\n  ]\n}\n")

    def export_one(self, data):
        stops = []
        for s in self.stops_of(data.get("stops", "")):
            if self.is_dict(s):
                stops.append({
                    "title": self.text_or_empty(s.get("title", "")),
                    "description": self.text_or_empty(
                        s.get("description", "")),
                    "media": self.text_or_empty(s.get("media", "")),
                })
        item = {
            "title": data["title"],
            "description": data.get("description", ""),
            "cover_url": data.get("cover_url", ""),
            "stops": stops,
        }
        minutes = data.get("duration_minutes", None)
        if minutes is not None and minutes != "":
            item["duration_minutes"] = minutes
        if data.get("duration", "") != "":
            item["duration"] = data.get("duration", "")
        price = data.get("price", None)
        if price is not None and price != "":
            item["price"] = price
            item["currency"] = data.get("currency", "")
        item["loop"] = data.get("loop", False) == True
        return item

    def copy_export(self):
        if self.export_text == "":
            return
        copy(self.export_text)
        toast("JSON copied. Paste it into a file ending in .json",
              kind="success")

    # --- Import: reading ------------------------------------------------

    def set_import_text(self, value):
        self.import_text = value
        self.checked = False       # what was found no longer matches the text

    def clear_import(self):
        self.import_text = ""
        self.file_name = ""
        self.checked = False
        self.found = []
        self.ready = 0
        self.parse_error = ""

    def upload_error(self, message):
        toast(message, kind="warning")

    async def picked(self, files):
        if len(files) == 0 or self.reading:
            return
        self.reading = True
        try:
            data = await binary.read(files[0]["url"])
            if len(data) == 0:
                toast("This file is empty or could not be read.",
                      kind="warning")
            else:
                self.import_text = self.utf8(data)
                self.file_name = files[0]["name"]
                self.examine()
        except Exception as e:
            toast(e.message, kind="danger")
        self.reading = False

    def utf8(self, data):
        """Decode UTF-8 bytes into text. A broken sequence becomes U+FFFD; a
        byte order mark at the start is dropped."""
        codes = []
        need = 0
        point = 0
        for i in range(len(data)):
            b = data[i]
            if need > 0 and b >= 128 and b < 192:
                point = point * 64 + (b % 64)
                need -= 1
                if need == 0:
                    if point >= 65536:
                        rest = point - 65536
                        codes.append(55296 + rest // 1024)
                        codes.append(56320 + rest % 1024)
                    elif not (point == 65279 and len(codes) == 0):
                        codes.append(point)
            else:
                if need > 0:
                    codes.append(65533)      # a sequence cut short
                    need = 0
                if b < 128:
                    codes.append(b)
                elif b >= 240 and b < 248:
                    point = b % 8
                    need = 3
                elif b >= 224:
                    point = b % 16
                    need = 2
                elif b >= 192:
                    point = b % 32
                    need = 1
                else:
                    codes.append(65533)
        if need > 0:
            codes.append(65533)
        return codec.chars(codes)

    # --- Import: checking -----------------------------------------------

    def is_text(self, value):
        return value is not None and json.dumps(value)[:1] == "\""

    def is_list(self, value):
        return value is not None and json.dumps(value)[:1] == "["

    def is_dict(self, value):
        return value is not None and json.dumps(value)[:1] == "{"

    def is_number(self, value):
        if value is None or value == True or value == False:
            return False
        shown = json.dumps(value)
        return len(shown) > 0 and all(
            ch in "0123456789.-+eE" for ch in shown)

    def text_or_empty(self, value):
        return value if self.is_text(value) else ""

    def is_link(self, value):
        return value == "" or value[:8].lower() == "https://"

    def is_currency(self, value):
        return len(value) == 3 and all(
            ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" for ch in value)

    def check_text(self):
        """Read the text as a VistaPeg export: "" when it is one, or what is
        wrong with it as a whole."""
        if self.import_text.strip() == "":
            return "Choose a .json file or paste the JSON first."
        return ""

    def examine(self):
        self.found = []
        self.ready = 0
        self.parse_error = self.check_text()
        self.checked = True
        if self.parse_error != "":
            return
        parsed = None
        try:
            parsed = json.loads(self.import_text)
        except Exception as e:
            self.parse_error = ("This is not valid JSON. Copy the whole "
                                "export, from the first { to the last }.")
            return
        if not self.is_dict(parsed):
            self.parse_error = "This is not a VistaPeg export."
            return
        if parsed.get("format", "") != FORMAT:
            self.parse_error = ("This is not a VistaPeg export: it has no "
                                f"\"format\": \"{FORMAT}\".")
            return
        version = parsed.get("version", None)
        if not self.is_number(version) or version > VERSION:
            self.parse_error = ("This export comes from a newer VistaPeg. "
                                "Update VistaPeg, then try again.")
            return
        listed = parsed.get("itineraries", None)
        if not self.is_list(listed) or len(listed) == 0:
            self.parse_error = "This export holds no itineraries."
            return
        if len(listed) > MAX_IMPORT:
            self.parse_error = (f"This export holds {len(listed)} "
                                f"itineraries. Import at most {MAX_IMPORT} "
                                "at a time.")
            return
        found = []
        ready = 0
        n = 1
        for item in listed:
            entry = self.check_one(item, n)
            if entry["ok"]:
                ready += 1
            found.append(entry)
            n += 1
        self.found = found
        self.ready = ready

    def check_one(self, item, n):
        """One itinerary of the file: the row to add, or why it cannot be."""
        entry = {"n": n, "title": f"Itinerary {n}", "stops": "",
                 "ok": False, "reason": "", "data": {}}
        if not self.is_dict(item):
            entry["reason"] = "Not an itinerary."
            return entry
        title = item.get("title", "")
        if not self.is_text(title) or title.strip() == "":
            entry["reason"] = "It has no title."
            return entry
        title = title.strip()
        entry["title"] = title[:MAX_TITLE]
        if len(title) > MAX_TITLE:
            entry["reason"] = f"Its title is longer than {MAX_TITLE} characters."
            return entry
        description = item.get("description", "")
        if not self.is_text(description) or len(description) > MAX_TEXT:
            entry["reason"] = "Its description is not valid text."
            return entry
        cover = item.get("cover_url", "")
        if (not self.is_text(cover) or len(cover) > MAX_LINK
                or not self.is_link(cover.strip())):
            entry["reason"] = "Its cover photo link must start with https://"
            return entry
        listed = item.get("stops", None)
        if not self.is_list(listed) or len(listed) == 0:
            entry["reason"] = "It has no stops."
            return entry
        if len(listed) > MAX_STOPS:
            entry["reason"] = f"It has more than {MAX_STOPS} stops."
            return entry
        entry["stops"] = self.stops_label(len(listed))
        stops = []
        number = 1
        for s in listed:
            problem = self.stop_problem(s, number)
            if problem != "":
                entry["reason"] = problem
                return entry
            stops.append({"title": s["title"].strip(),
                          "description": s.get("description", "").strip(),
                          "media": s.get("media", "").strip()})
            number += 1
        data = {"title": title, "description": description.strip(),
                "cover_url": cover.strip(), "stops": json.dumps(stops)}
        minutes = item.get("duration_minutes", None)
        if minutes is not None:
            if (not self.is_number(minutes) or minutes < 0
                    or minutes > MAX_MINUTES or minutes != int(minutes)):
                entry["reason"] = "Its duration is not a whole number of minutes."
                return entry
            if minutes > 0:
                data["duration_minutes"] = minutes
        label = item.get("duration", "")
        if not self.is_text(label) or len(label) > MAX_TITLE:
            entry["reason"] = "Its duration is not valid text."
            return entry
        if label.strip() != "":
            data["duration"] = label.strip()
        price = item.get("price", None)
        if price is not None:
            if not self.is_number(price) or price < 0:
                entry["reason"] = "Its price is not a number."
                return entry
            currency = item.get("currency", "")
            if not self.is_text(currency) or not self.is_currency(currency):
                entry["reason"] = ("Its currency must be a 3-letter code, "
                                   "like USD.")
                return entry
            data["price"] = price
            data["currency"] = currency
        loop = item.get("loop", False)
        if not (loop == True or loop == False):
            entry["reason"] = "Its round trip setting must be true or false."
            return entry
        data["loop"] = loop
        entry["ok"] = True
        entry["data"] = data
        return entry

    def stop_problem(self, s, number):
        if not self.is_dict(s):
            return f"Stop {number} is not a stop."
        title = s.get("title", "")
        if not self.is_text(title) or title.strip() == "":
            return f"Stop {number} has no title."
        if len(title) > MAX_TITLE:
            return f"The title of stop {number} is too long."
        description = s.get("description", "")
        if not self.is_text(description) or len(description) > MAX_TEXT:
            return f"The description of stop {number} is not valid text."
        media = s.get("media", "")
        if (not self.is_text(media) or len(media) > MAX_LINK
                or not self.is_link(media.strip())):
            return f"The link of stop {number} must start with https://"
        return ""

    # --- Import: adding -------------------------------------------------

    async def make_table(self):
        """The itinerary list, made the way the editor makes it."""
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
                {"id": "duration_minutes", "name": "Duration (minutes)",
                 "type": "number", "position": 5500,
                 "options": {"min": 0, "decimal_places": 0}},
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

    async def run_import(self):
        if self.importing or self.ready == 0:
            return
        self.importing = True
        try:
            if self.table == "":
                await self.find_table()
            if self.table == "":
                try:
                    await self.make_table()
                except Exception as e:
                    await self.find_table()  # someone else may have made it
                    if self.table == "":
                        toast(e.message, kind="danger")
            if self.table != "":
                # Rows arrive highest position first. The new ones go on
                # top, in the file's order.
                top = await workpeg.get_rows(self.table, limit=1)
                base = top[0]["position"] if len(top) > 0 else 0
                good = [f for f in self.found if f["ok"]]
                rows = []
                step = len(good)
                for f in good:
                    rows.append({"data": f["data"],
                                 "position": base + step * 1000})
                    step -= 1
                await workpeg.add_rows(self.table, rows)
                count = len(rows)
                toast("1 itinerary imported" if count == 1
                      else f"{count} itineraries imported", kind="success")
                self.clear_import()
                self.loading = True
                await self.load()
                self.tab = 0
        except Exception as e:
            toast(e.message, kind="danger")
        self.importing = False

    def open_home(self):
        navigate(biz_url("/"))

    # --- Drawing --------------------------------------------------------

    def build(self):
        return Padding(
            ConstrainedBox(
                Column(
                    PageHeader(
                        "Import & export",
                        "Keep a copy of your tours, or move them to "
                        "another business.",
                        Button("My itineraries", variant="outline-gray",
                               icon="route", on_click=self.open_home),
                    ),
                    Tabs(
                        Tab("Export", self.export_tab(), icon="file-export"),
                        Tab("Import", self.import_tab(), icon="file-import"),
                        value=self.tab, on_change=self.set_tab,
                    ),
                    gap=24,
                ),
                max_width=960,
            ),
            all=24,
        )

    def export_tab(self):
        if self.loading:
            return LoadingState("Loading your itineraries...")
        elif self.error != "":
            return ErrorState(
                self.error,
                Button("Try again", variant="outline-gray", icon="refresh",
                       on_click=self.retry),
            )
        elif len(self.items) == 0:
            return EmptyState(
                "file-export", "Nothing to export yet",
                "Create an itinerary, or import some from another business. "
                "If you expected some here, you may not have access.",
                Button("Import itineraries", variant="outline-gray",
                       icon="file-import",
                       on_click=lambda: self.set_tab(1)),
            )
        else:
            return Column(
                Container(
                    Column(
                        Row(
                            Expanded(Text("Itineraries to export",
                                          variant="heading")),
                            Button("All", variant="link-gray", size="sm",
                                   on_click=self.select_all),
                            Button("None", variant="link-gray", size="sm",
                                   on_click=self.select_none),
                            align="center", gap=8,
                        ),
                        Text(f"Showing the first {READ_LIMIT}.",
                             variant="caption", visible=self.capped),
                        *[Row(
                            Checkbox(checked=i["id"] in self.selected,
                                     on_change=lambda v: self.toggle(
                                         i["id"], v),
                                     aria_label=f"Export {i['title']}"),
                            Expanded(Text(i["title"])),
                            Tag(i["stops"], tone="neutral", icon="map-pin"),
                            align="center", gap=8, key=f"pick-{i['id']}",
                          ) for i in self.items],
                        gap=8,
                    ),
                    variant="card", padding=24,
                ),
                Container(
                    Column(
                        Row(
                            Expanded(Column(
                                Text("JSON", variant="heading"),
                                Text(self.export_summary(), variant="muted"),
                                gap=4,
                            )),
                            self.copy_button(),
                            align="center", gap=16,
                        ),
                        Text("Workpeg pages cannot save a .json file for "
                             "you yet. Copy the JSON, paste it into a text "
                             "file and save it with a name ending in .json. "
                             "To move the tours, open Import in the other "
                             "business and choose that file.",
                             variant="caption"),
                        Container(
                            Code(self.export_text),
                            style={"maxHeight": "320px", "overflow": "auto"},
                            visible=self.export_text != "",
                        ),
                        gap=16,
                    ),
                    variant="card", padding=24,
                ),
                gap=16,
            )

    def export_summary(self):
        if len(self.selected) == 0:
            return "Choose at least one itinerary."
        elif len(self.selected) == 1:
            return "1 itinerary, with its stops and tour details."
        else:
            return (f"{len(self.selected)} itineraries, with their stops "
                    "and tour details.")

    def copy_button(self):
        if len(self.selected) == 0:
            return Button("Copy JSON", icon="copy", disabled=True)
        else:
            return Button("Copy JSON", icon="copy",
                          on_click=self.copy_export)

    def import_tab(self):
        return Column(
            Container(
                Column(
                    Text("Choose the export", variant="heading"),
                    FileUpload(on_select=self.picked,
                               on_error=self.upload_error,
                               accept=".json,application/json,text/plain",
                               max_size=2, preview=False,
                               label="Choose a .json file or drop it here"),
                    Text(self.reading_label(), variant="caption",
                         visible=self.reading or self.file_name != ""),
                    Input(
                        TextArea(value=self.import_text,
                                 on_change=self.set_import_text, rows=6,
                                 placeholder="{ \"format\": \"vistapeg."
                                             "itineraries\", ... }"),
                        label="Or paste the JSON",
                        hint="What Export copied, in this business or "
                             "another one.",
                    ),
                    Row(
                        Spacer(),
                        Button("Clear", variant="ghost-gray",
                               on_click=self.clear_import,
                               visible=self.import_text != ""),
                        Button("Check", variant="outline-gray",
                               icon="list-check", on_click=self.examine),
                        gap=8,
                    ),
                    gap=16,
                ),
                variant="card", padding=24,
            ),
            self.import_result(),
            gap=16,
        )

    def reading_label(self):
        if self.reading:
            return "Reading the file..."
        else:
            return f"Read from {self.file_name}"

    def import_result(self):
        if not self.checked:
            return Text("Nothing is added until you press Import. Imported "
                        "itineraries are added as new ones: nothing you "
                        "have is changed.", variant="caption")
        elif self.parse_error != "":
            return ErrorState(
                self.parse_error,
                Button("Clear", variant="outline-gray",
                       on_click=self.clear_import),
            )
        else:
            return Container(
                Column(
                    Row(
                        Expanded(Column(
                            Text("Found in the export", variant="heading"),
                            Text(self.found_summary(), variant="muted"),
                            gap=4,
                        )),
                        self.import_button(),
                        align="center", gap=16,
                    ),
                    Text("Your itinerary list has no place yet for "
                         "duration, price and round trip, so they will be "
                         "left out. To keep them, open any itinerary in the "
                         "editor and choose Add tour details first.",
                         tone="warning", visible=not self.has_extras),
                    Divider(),
                    *[self.found_row(f) for f in self.found],
                    gap=16,
                ),
                variant="card", padding=24,
            )

    def found_summary(self):
        skipped = len(self.found) - self.ready
        if skipped == 0:
            return "Everything is ready to import."
        elif self.ready == 0:
            return "None of these can be imported. See why below."
        elif skipped == 1:
            return "1 cannot be imported and will be left out."
        else:
            return f"{skipped} cannot be imported and will be left out."

    def found_row(self, f):
        return Row(
            Icon("circle-check" if f["ok"] else "alert-triangle"),
            Expanded(Column(
                Text(f["title"], weight="semibold"),
                Text(f["stops"], variant="caption",
                     visible=f["ok"] and f["stops"] != ""),
                Text(f["reason"], tone="warning", visible=not f["ok"]),
                gap=4,
            )),
            align="start", gap=8, key=f"found-{f['n']}",
        )

    def import_button(self):
        if self.importing:
            return Button("Importing...", icon="file-import", disabled=True)
        elif self.ready == 0:
            return Button("Import", icon="file-import", disabled=True)
        elif self.ready == 1:
            return Button("Import 1 itinerary", icon="file-import",
                          on_click=self.run_import)
        else:
            return Button(f"Import {self.ready} itineraries",
                          icon="file-import", on_click=self.run_import)
