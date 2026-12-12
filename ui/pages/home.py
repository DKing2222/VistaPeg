"""My itineraries: the guide's dashboard.

One card per itinerary, newest first, with its actions: copy the share link,
edit, clone and delete (after asking). The list reads a window of rows and
offers "Show more" when the window comes back full. Every state is drawn:
loading, error, not set up, empty and the cards themselves.

When the guide turns on "Photo cards" in their profile, each cover fills its
card edge to edge, with the title and details over a dark, blurred glow.
"""
from workpeg.ui import (
    App, State, Padding, Column, Row, Wrap, Container, ConstrainedBox,
    Expanded, Spacer, Stack, Positioned, Center, Text, Icon, Button, Image,
    Tag, Modal, biz_url, copy, dates,
    json, location, navigate, on_table_change, set_title, store, toast,
    workpeg,
)

from components import EmptyState, ErrorState, LoadingState, PageHeader

# The same table label the editor uses (pages/editor.py).
TABLE_NAMESPACE = "vistapeg_itineraries"
PROFILE = "vistapeg_profile"
PAGE = 50


class HomePage(App):
    table = State("")          # per page: a table uuid belongs to ONE business
    rows = State([])           # the rows as the server sent them
    # What each card shows, worked out once in load(), never in build():
    # {"id", "title", "description", "cover", "stops" (a label), "added"}
    cards = State([])
    limit = State(50)          # the window of rows this page reads (PAGE)
    more = State(False)        # the window was full, so there may be more
    loading = State(True)
    error = State("")
    needs_setup = State(False)
    busy = State(False)        # a clone or a delete is running
    confirming = State(False)
    confirm_id = State(0)
    confirm_title = State("")
    photo_cards = State(False)  # the guide's "Photo cards" setting

    async def on_mount(self):
        store.page_title = "My itineraries"
        set_title("My itineraries")
        on_table_change(self.changed)      # register BEFORE the first await
        await self.load()

    async def changed(self, event):
        await self.load()                  # whatever the kind, fetch again

    async def find_table(self):
        tables = await workpeg.get_tables(TABLE_NAMESPACE)
        if len(tables) > 0:
            self.table = tables[0]["uuid"]
        else:
            self.table = ""
        self.needs_setup = self.table == ""

    async def load(self):
        try:
            if self.table == "":
                await self.find_table()
                await self.load_settings()
            if self.table != "":
                rows = await workpeg.get_rows(self.table, limit=self.limit)
                self.rows = rows
                self.more = len(rows) == self.limit
                self.cards = self.describe(rows)
            self.error = ""
        except Exception as e:
            self.error = e.message
        self.loading = False

    async def load_settings(self):
        # A display choice only: when the profile cannot be read, the page
        # keeps the standard cards rather than showing an error.
        try:
            tables = await workpeg.get_tables(PROFILE)
            if len(tables) > 0:
                rows = await workpeg.get_rows(tables[0]["uuid"], limit=1)
                if len(rows) > 0:
                    self.photo_cards = (
                        rows[0]["data"].get("photo_cards", False) == True)
        except Exception as e:
            self.photo_cards = False

    def describe(self, rows):
        cards = []
        for r in rows:
            raw = r["data"].get("stops", "")
            stops = json.loads(raw) if raw else []
            text = r["data"].get("description", "")
            short = text[:140] + "..." if len(text) > 140 else text
            cards.append({
                "id": r["id"],
                "title": r["data"]["title"],
                "description": short,
                "cover": r["data"].get("cover_url", ""),
                "stops": "1 stop" if len(stops) == 1 else f"{len(stops)} stops",
                "duration": r["data"].get("duration", ""),
                "loop": r["data"].get("loop", False) == True,
                "price": self.price_label(r["data"].get("price", None),
                                          r["data"].get("currency", "")),
                "added": dates.format(
                    dates.to_epoch(r["created_at"][:19], "UTC"), "medium"),
            })
        return cards

    def price_label(self, price, currency):
        """25 -> "25 USD", 12.5 -> "12.50 USD", 0 -> "Free", none -> ""."""
        if price is None or price == "":
            return ""
        amount = float(price)
        if amount == 0:
            return "Free"
        whole = amount == int(amount)
        text = f"{int(amount)}" if whole else f"{round(amount * 100) / 100}"
        if not whole and len(text) - text.index(".") == 2:
            text = text + "0"
        return f"{text} {currency}" if currency else text

    async def retry(self):
        self.loading = True
        await self.load()

    async def show_more(self):
        self.limit += PAGE
        await self.load()

    # --- Actions --------------------------------------------------------

    def open_create(self):
        navigate(biz_url("/create"))

    def open_edit(self, row_id):
        navigate(biz_url(f"/itineraries/{row_id}/edit"))

    def open_view(self, row_id):
        navigate(biz_url(f"/view/{row_id}"))

    def copy_link(self, row_id):
        copy(location.origin + biz_url(f"/view/{row_id}"))
        toast("Link copied!", kind="success")

    async def clone(self, row_id):
        if self.busy or self.table == "":
            return
        self.busy = True
        try:
            # Read the row again, so the copy holds what the server holds.
            source = await workpeg.get_row(self.table, row_id)
            data = {}
            for key in source["data"]:
                data[key] = source["data"][key]
            data["title"] = source["data"]["title"] + " (copy)"
            # Rows arrive highest position first; put the copy on top.
            top = self.rows[0]["position"] if len(self.rows) > 0 else 0
            await workpeg.add_row(self.table,
                                  {"data": data, "position": top + 1000})
            toast("Itinerary cloned", kind="success")
            await self.load()
        except Exception as e:
            toast(e.message, kind="danger")
        self.busy = False

    def ask_delete(self, row_id, title):
        self.confirm_id = row_id
        self.confirm_title = title
        self.confirming = True

    def cancel_delete(self):
        self.confirming = False

    async def remove(self):
        if self.busy or self.confirm_id == 0:
            return
        self.busy = True
        try:
            await workpeg.delete_row(self.table, self.confirm_id)
            self.confirming = False
            self.confirm_id = 0
            toast("Itinerary deleted", kind="success")
            await self.load()
        except Exception as e:
            toast(e.message, kind="danger")
        self.busy = False

    # --- Drawing --------------------------------------------------------

    def build(self):
        return Padding(
            ConstrainedBox(
                Column(
                    PageHeader(
                        "My itineraries",
                        "Your tours, ready to share with a single link.",
                        # One primary action per view: while the list is
                        # empty, the empty state carries it instead.
                        Button("New itinerary", icon="plus",
                               on_click=self.open_create,
                               visible=len(self.cards) > 0),
                    ),
                    self.body(),
                    Modal(
                        Column(
                            Text(f"\"{self.confirm_title}\" will be deleted "
                                 "for everyone in this business, and its "
                                 "shared link will stop working. This "
                                 "cannot be undone."),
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
                        title="Delete this itinerary?",
                    ),
                    gap=24,
                ),
                max_width=960,
            ),
            all=24,
        )

    def body(self):
        if self.loading:
            return LoadingState("Loading your itineraries...")
        elif self.error != "":
            return ErrorState(
                self.error,
                Button("Try again", variant="outline-gray", icon="refresh",
                       on_click=self.retry),
            )
        elif self.needs_setup or len(self.cards) == 0:
            # Creating the first itinerary also sets the list up.
            return EmptyState(
                "route", "No itineraries yet",
                "Create your first tour: stops, photos and a contact "
                "button.",
                Button("New itinerary", icon="plus",
                       on_click=self.open_create),
            )
        else:
            return Column(
                *[self.card(c) for c in self.cards],
                self.footer(),
                gap=16,
            )

    def card(self, c):
        if self.photo_cards:
            return self.photo_card(c)
        else:
            return self.standard_card(c)

    def standard_card(self, c):
        return Container(
            Column(
                Image(c["cover"], alt=f"Cover of {c['title']}", height=160,
                      radius=8, visible=c["cover"] != ""),
                Column(
                    Text(c["title"], variant="heading"),
                    Text(c["description"], variant="muted",
                         visible=c["description"] != ""),
                    gap=4,
                ),
                Wrap(
                    Tag(c["stops"], tone="neutral",
                        icon="map-pin"),
                    Tag(c["duration"], tone="neutral", icon="clock",
                        visible=c["duration"] != ""),
                    Tag("Round trip", tone="info", icon="repeat",
                        visible=c["loop"]),
                    Tag(c["price"], tone="success", icon="cash",
                        visible=c["price"] != ""),
                    Text(f"Added {c['added']}", variant="caption"),
                    spacing=8, run_spacing=8, cross_alignment="center",
                ),
                self.actions(c),
                gap=16,
            ),
            variant="card", padding=24, key=f"itinerary-{c['id']}",
        )

    def photo_card(self, c):
        # The cover fills the whole card, edge to edge and top to bottom;
        # everything else sits over it. Layers, bottom up: the cover, a
        # blurred band over its lower part, a darkening gradient over the
        # whole card (deepest at the bottom), then the words and buttons.
        # The card clips its layers, so the cover zoomed on hover never
        # shows past the glow. Hovering lifts the card, zooms the cover and
        # deepens the blur and the darkness.
        return Container(
            Stack(
                self.cover(c),
                Positioned(
                    Container(
                        height=300,
                        style={
                            "maskImage": "linear-gradient(to top, "
                                         "var(--color-black) 55%, "
                                         "transparent)",
                            "transition": "backdrop-filter 0.3s ease",
                            ":rest": {"backdropFilter": "blur(6px)"},
                            ":group-hover": {"backdropFilter": "blur(14px)"},
                        },
                    ),
                    left=0, right=0, bottom=0,
                ),
                Positioned(
                    Container(
                        style={
                            "height": "100%",
                            "background": "linear-gradient(to top, "
                                          "color-mix(in srgb, "
                                          "var(--color-black) 92%, "
                                          "transparent) 0%, "
                                          "color-mix(in srgb, "
                                          "var(--color-black) 75%, "
                                          "transparent) 40%, "
                                          "color-mix(in srgb, "
                                          "var(--color-black) 20%, "
                                          "transparent) 75%, "
                                          "transparent 100%)",
                            "transition": "opacity 0.3s ease",
                            ":rest": {"opacity": "0.8"},
                            ":group-hover": {"opacity": "1"},
                        },
                    ),
                    top=0, left=0, right=0, bottom=0,
                ),
                Positioned(
                    Container(
                        Column(
                            Text(c["title"], variant="heading",
                                 style={"color": "var(--color-white)"}),
                            Text(c["description"], variant="caption",
                                 style={"color": "color-mix(in srgb, "
                                                 "var(--color-white) 80%, "
                                                 "transparent)"},
                                 visible=c["description"] != ""),
                            Wrap(
                                Tag(c["stops"], tone="neutral",
                                    icon="map-pin"),
                                Tag(c["duration"], tone="neutral",
                                    icon="clock",
                                    visible=c["duration"] != ""),
                                Tag("Round trip", tone="info", icon="repeat",
                                    visible=c["loop"]),
                                Tag(c["price"], tone="success", icon="cash",
                                    visible=c["price"] != ""),
                                Text(f"Added {c['added']}", variant="caption",
                                     style={"color": "color-mix(in srgb, "
                                                     "var(--color-white) "
                                                     "70%, transparent)"}),
                                spacing=8, run_spacing=8,
                                cross_alignment="center",
                            ),
                            self.actions(c),
                            gap=8, align="start",
                        ),
                        padding=16,
                    ),
                    left=0, right=0, bottom=0,
                ),
            ),
            group=True, key=f"itinerary-{c['id']}",
            style={
                "overflow": "hidden", "position": "relative",
                "borderRadius": "var(--radius-lg)",
                "background": "var(--color-surface-sunken)",
                "transition": "transform 0.3s ease, box-shadow 0.3s ease",
                ":rest": {"transform": "none",
                          "boxShadow": "var(--shadow-sm)"},
                ":hover": {"transform": "translateY(-3px)",
                           "boxShadow": "var(--shadow-lg)"},
            },
        )

    def cover(self, c):
        # 400 px tall: room for the cover to show above the words, and for
        # the buttons to wrap onto two rows on a phone.
        if c["cover"] != "":
            return Image(c["cover"], alt=f"Cover of {c['title']}",
                         width="100%", height=400, fit="cover",
                         style={"display": "block",
                                "transition": "transform 0.5s ease",
                                ":rest": {"transform": "scale(1)"},
                                ":group-hover": {"transform": "scale(1.05)"}})
        else:
            # No cover: a quiet surface with an icon above the words.
            return Container(
                Center(Icon("route", size=40)),
                height=400,
                style={"background": "linear-gradient(to bottom, "
                                     "var(--color-brand-primary-subtle), "
                                     "var(--color-surface-sunken))",
                       "width": "100%", "paddingBottom": "200px"},
            )

    def actions(self, c):
        return Wrap(
            Button("Copy link", variant="secondary-color",
                   icon="copy",
                   on_click=lambda: self.copy_link(c["id"])),
            Button("Preview", variant="outline-gray", icon="eye",
                   on_click=lambda: self.open_view(c["id"])),
            Button("Edit", variant="outline-gray", icon="pencil",
                   on_click=lambda: self.open_edit(c["id"])),
            Button("Clone", variant="ghost-gray", icon="files",
                   on_click=lambda: self.clone(c["id"])),
            Button("", variant="ghost-gray", icon="trash",
                   error=True, aria_label="Delete itinerary",
                   on_click=lambda: self.ask_delete(c["id"],
                                                    c["title"])),
            spacing=8, run_spacing=8,
        )

    def footer(self):
        if self.more:
            return Row(
                Text(f"Showing the first {len(self.cards)}",
                     variant="caption"),
                Spacer(),
                Button("Show more", variant="outline-gray", size="sm",
                       on_click=self.show_more),
                align="center",
            )
        else:
            return Text(self.count_label(), variant="caption")

    def count_label(self):
        if len(self.cards) == 1:
            return "1 itinerary"
        else:
            return f"{len(self.cards)} itineraries"

    def delete_button(self):
        if self.busy:
            return Button("Deleting...", error=True, disabled=True)
        else:
            return Button("Delete itinerary", error=True,
                          on_click=self.remove)
