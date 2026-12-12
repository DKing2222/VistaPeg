"""The shared view of one itinerary: what a traveller sees from the link.

It reads the itinerary row and the guide's profile, then draws the cover,
the stops in order (photo, video file or outside video link) and a large
"Contact the guide" button that offers a call (tel:) or an email (mailto:),
copies those details, and sends the guide a message (when the guide set up
Messages).
The stops can be read as a list or as a gallery, and a stylised route map
links them in order. When the guide turns on "Steps view" in their
profile, a third layout shows the stops as full-bleed photo cards on a
horizontal, scrollable rail, and the page opens on it. (In code and in the
profile column it is still called "timeline", so no data has to move.)

Workpeg only lets signed-in members of the business read its tables, so for
now this page shows data to them, not to anonymous visitors.
"""
from workpeg.ui import (
    App, State, Padding, Column, Row, Wrap, Container, ConstrainedBox,
    Expanded, Spacer, Stack, Positioned, Center, Text, Icon, Button, Image,
    Video, Link, Avatar, Tag, Divider, Input, TextInput, TextArea,
    Modal, ToggleGroup, ToggleButton, Canvas, Circle, Ellipse, Path,
    CanvasText,
    biz_url, copy, json, math, navigate, route, set_title, store, toast,
    user, workpeg,
)

from components import EmptyState, ErrorState, LoadingState

ITINERARIES = "vistapeg_itineraries"
PROFILE = "vistapeg_profile"
CALENDAR = "vistapeg_calendar"
BOOKINGS = "vistapeg_bookings"
MESSAGES = "vistapeg_messages"

# The route map is drawn on a Canvas, the one place where raw colours are
# expected: a canvas cannot read the theme's CSS tokens. The app is always
# dark, so these are picked for a dark card. ROUTE_COLOUR is the theme's
# primary amber.
MAP_WIDTH = 320            # fits a 375 px phone inside the page's padding
MAP_LEFT = 44
MAP_RIGHT = 276
MAP_TOP = 36
MAP_STEP = 76              # vertical distance between two stops
# A round trip of three stops or more is drawn as a ring instead: the stops
# go clockwise from the top around an oval, and the trail closes on itself.
RING_CENTRE = 160
RING_RX = 36               # narrow, so the labels beside it have room
RING_MIN_RY = 70
RING_RY_PER_STOP = 22
ROUTE_COLOUR = "#f5a524"
ROUTE_TRAIL = "rgba(245, 165, 36, 0.45)"
MARKER_TEXT = "#1a1205"
LABEL_COLOUR = "#e4e4e7"


class ViewPage(App):
    itinerary_id = State(0)
    loading = State(True)
    error = State("")
    missing = State(False)     # no itinerary list here, or no access to it
    title = State("")
    description = State("")
    cover = State("")
    # Each stop: {"number", "title", "description", "media", "kind"}, with
    # kind "image", "video" (a file the page can play), "link" (a video on
    # another site) or "none". Worked out once in load(), never in build().
    stops = State([])
    guide_name = State("")
    guide_photo = State("")
    phone = State("")
    phone_href = State("")
    email_address = State("")
    email_href = State("")
    contacting = State(False)
    # Online booking is open when the guide set up a calendar and this
    # tour has a duration the calendar can compute with.
    book_open = State(False)
    # Messages: the form in the contact dialog, when the guide set up the
    # messages table. can_contact: a phone, an email or the form exists.
    msg_table = State("")
    can_contact = State(False)
    msg_name = State("")
    msg_email = State("")
    msg_phone = State("")
    msg_text = State("")
    msg_sending = State(False)
    msg_sent = State(False)
    minutes = State(0)
    # "list" or "gallery". A display preference, so it may follow the person
    # from one visit to the next; it holds no business data.
    layout = State("list", persist="vistapeg-stops-layout")
    # Whether this visitor ever picked a layout. Until they do, a guide's
    # timeline setting decides which layout the page opens on.
    layout_chosen = State(False, persist="vistapeg-stops-layout-chosen")
    timeline_on = State(False)  # the guide's "Steps view" setting
    # The route map, worked out once in show(): the trail's points and one
    # marker per stop, {"number", "x", "y", "label", "lx", "align"}.
    map_points = State([])
    map_markers = State([])
    map_height = State(0)
    # A round trip's trail is the oval its stops sit on; rx 0 draws none.
    ring_cy = State(0)
    ring_rx = State(0)
    ring_ry = State(0)
    map_caption = State("")    # "5 stops" or "5 stops, round trip"
    # A ring around stop 1 marks where a round trip starts and ends; r 0
    # draws nothing.
    start_x = State(0)
    start_y = State(0)
    start_ring = State(0)
    loop = State(False)        # the itinerary is a round trip
    first_title = State("")
    duration = State("")
    price = State("")          # ready to show: "25 USD", "Free" or ""

    async def on_mount(self):
        store.page_title = "Itinerary"
        # route.* is a live read of the URL: capture it before any await.
        self.itinerary_id = int(route.itinerary_id)
        await self.load()

    async def load(self):
        try:
            tables = await workpeg.get_tables(ITINERARIES)
            if len(tables) == 0:
                self.missing = True
            else:
                row = await workpeg.get_row(tables[0]["uuid"],
                                            self.itinerary_id)
                self.show(row)
                await self.load_guide()
                self.pick_layout()
                await self.check_booking()
                await self.check_messages()
            self.error = ""
        except Exception as e:
            self.error = e.message
        self.loading = False

    def show(self, row):
        self.title = row["data"]["title"]
        self.description = row["data"].get("description", "")
        self.cover = row["data"].get("cover_url", "")
        self.duration = row["data"].get("duration", "")
        self.price = self.price_label(row["data"].get("price", None),
                                      row["data"].get("currency", ""))
        self.loop = row["data"].get("loop", False) == True
        minutes = row["data"].get("duration_minutes", None)
        self.minutes = (int(minutes) if minutes is not None and minutes != ""
                        else 0)
        set_title(self.title)
        store.page_title = self.title
        raw = row["data"].get("stops", "")
        saved = json.loads(raw) if raw else []
        stops = []
        number = 1
        for s in saved:
            media = s.get("media", "")
            title = s.get("title", "")
            description = s.get("description", "")
            short = (description[:110] + "..." if len(description) > 110
                     else description)
            stops.append({"number": number, "title": title,
                          "description": description, "short": short,
                          "media": media, "kind": self.kind_of(media),
                          "first": number == 1,
                          "last": number == len(saved)})
            number += 1
        self.stops = stops
        self.first_title = stops[0]["title"] if len(stops) > 0 else ""
        count = "1 stop" if len(stops) == 1 else f"{len(stops)} stops"
        if self.loop and len(stops) >= 3:
            self.ring_map(stops)
            self.map_caption = f"{count}, round trip"
        else:
            self.zigzag_map(stops)
            self.map_caption = count

    def zigzag_map(self, stops):
        # The route zigzags down the card: odd stops on the left, even
        # stops on the right, each label on the inner side of its marker.
        points = []
        markers = []
        for s in stops:
            number = s["number"]
            left = number % 2 == 1
            x = MAP_LEFT if left else MAP_RIGHT
            y = MAP_TOP + (number - 1) * MAP_STEP
            label = (s["title"][:18] + "..." if len(s["title"]) > 18
                     else s["title"])
            points.append([x, y])
            markers.append({"number": number, "x": x, "y": y,
                            "label": label,
                            "lx": x + 26 if left else x - 26,
                            "align": "left" if left else "right"})
        self.map_points = points
        self.map_markers = markers
        self.ring_rx = 0
        self.ring_ry = 0
        self.start_ring = 0
        self.map_height = (MAP_TOP * 2 + (len(points) - 1) * MAP_STEP
                           if len(points) > 0 else 0)

    def ring_map(self, stops):
        # Clockwise from the top of an oval that grows with the number of
        # stops. A label sits outside its marker: to the right on the right
        # half (and at the very top and bottom), to the left otherwise.
        count = len(stops)
        ry = max(RING_MIN_RY, count * RING_RY_PER_STOP)
        cy = MAP_TOP + ry
        points = []
        markers = []
        for s in stops:
            angle = -math.pi / 2 + 2 * math.pi * (s["number"] - 1) / count
            x = round(RING_CENTRE + RING_RX * math.cos(angle))
            y = round(cy + ry * math.sin(angle))
            right = math.cos(angle) > -0.01
            label = (s["title"][:12] + "..." if len(s["title"]) > 12
                     else s["title"])
            points.append([x, y])
            markers.append({"number": s["number"], "x": x, "y": y,
                            "label": label,
                            "lx": x + 24 if right else x - 24,
                            "align": "left" if right else "right"})
        # The stops sit exactly on this oval, so it is the closed trail;
        # no open path is drawn.
        self.map_points = []
        self.map_markers = markers
        self.ring_cy = cy
        self.ring_rx = RING_RX
        self.ring_ry = ry
        self.start_x = points[0][0]
        self.start_y = points[0][1]
        self.start_ring = 21
        self.map_height = MAP_TOP * 2 + 2 * ry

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

    def kind_of(self, media):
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

    async def load_guide(self):
        tables = await workpeg.get_tables(PROFILE)
        if len(tables) == 0:
            return
        rows = await workpeg.get_rows(tables[0]["uuid"], limit=1)
        if len(rows) == 0:
            return
        data = rows[0]["data"]
        self.guide_name = data.get("name", "")
        self.guide_photo = data.get("photo_url", "")
        self.timeline_on = data.get("timeline", False) == True
        self.phone = data.get("phone", "").strip()
        # The profile only accepts digits, spaces and a leading "+"; a
        # tel: link takes the number without its spaces.
        digits = "".join([ch for ch in self.phone if ch != " "])
        self.phone_href = f"tel:{digits}" if digits != "" else ""
        self.email_address = data.get("email", "").strip()
        self.email_href = (f"mailto:{self.email_address}"
                           if self.email_address != "" else "")

    async def check_booking(self):
        if self.minutes <= 0:
            self.book_open = False
            return
        cal = await workpeg.get_tables(CALENDAR)
        book = await workpeg.get_tables(BOOKINGS)
        self.book_open = len(cal) > 0 and len(book) > 0

    async def check_messages(self):
        tables = await workpeg.get_tables(MESSAGES)
        self.msg_table = tables[0]["uuid"] if len(tables) > 0 else ""
        self.can_contact = (self.phone_href != "" or self.email_href != ""
                            or self.msg_table != "")

    def open_booking(self):
        navigate(biz_url(f"/view/{self.itinerary_id}/book"))

    async def retry(self):
        self.loading = True
        self.error = ""
        await self.load()

    def open_contact(self):
        self.msg_sent = False
        if self.msg_name == "" and self.msg_email == "":
            # A signed-in visitor's details are filled in for them.
            self.msg_name = f"{user.first_name} {user.last_name}".strip()
            self.msg_email = user.email
        self.contacting = True

    def copy_phone(self):
        copy(self.phone)
        toast("Phone number copied", kind="success")

    def copy_email(self):
        copy(self.email_address)
        toast("Email address copied", kind="success")

    def set_msg_name(self, value):
        self.msg_name = value

    def set_msg_email(self, value):
        self.msg_email = value.strip()

    def set_msg_phone(self, value):
        self.msg_phone = value

    def set_msg_text(self, value):
        self.msg_text = value

    def message_problem(self):
        if self.msg_text.strip() == "":
            return "Write your message first."
        if self.msg_name.strip() == "":
            return "Enter your name."
        if self.msg_email == "" and self.msg_phone.strip() == "":
            return "Add an email or a phone number so the guide can " \
                   "answer you."
        if self.msg_email != "" and ("@" not in self.msg_email
                                     or "." not in self.msg_email):
            return "This email address is not valid."
        return ""

    async def send_message(self):
        if self.msg_sending or self.msg_table == "":
            return
        reason = self.message_problem()
        if reason != "":
            toast(reason, kind="warning")
            return
        self.msg_sending = True
        try:
            top = await workpeg.get_rows(self.msg_table, limit=1)
            position = top[0]["position"] + 1000 if len(top) > 0 else 1000
            await workpeg.add_row(self.msg_table, {
                "data": {
                    "itinerary_id": self.itinerary_id,
                    "tour": self.title,
                    "name": self.msg_name.strip(),
                    "email": self.msg_email,
                    "phone": self.msg_phone.strip(),
                    "message": self.msg_text.strip(),
                    "read": False,
                    "account": user.email,
                },
                "position": position,
            })
            self.msg_text = ""
            self.msg_sent = True
        except Exception as e:
            toast(e.message, kind="danger")
        self.msg_sending = False

    def close_contact(self):
        self.contacting = False

    def back(self):
        navigate(biz_url("/"))

    def open_profile(self):
        navigate(biz_url("/profile"))

    def pick_layout(self):
        if self.timeline_on and not self.layout_chosen:
            self.layout = "timeline"
        elif not self.timeline_on and self.layout == "timeline":
            # Remembered from a guide who has since turned it off.
            self.layout = "list"

    def set_layout(self, value):
        # The group may hand back None if pressed off; keep a valid layout.
        if value == "gallery" or (value == "timeline" and self.timeline_on):
            self.layout = value
        else:
            self.layout = "list"
        self.layout_chosen = True

    # --- Drawing --------------------------------------------------------

    def build(self):
        return Padding(
            ConstrainedBox(self.body(), max_width=720),
            all=24,
        )

    def body(self):
        if self.loading:
            return LoadingState("Loading the itinerary...")
        elif self.missing:
            return EmptyState(
                "route", "This itinerary is not available",
                "It is not set up in this business, or you cannot see it.",
                Button("My itineraries", variant="outline-gray",
                       icon="arrow-left", on_click=self.back),
            )
        elif self.error != "":
            return ErrorState(
                self.error,
                Button("Try again", variant="outline-gray", icon="refresh",
                       on_click=self.retry),
            )
        else:
            return Column(
                Image(self.cover, alt=f"Cover of {self.title}", height=280,
                      radius=12, visible=self.cover[:8] == "https://"),
                Column(
                    Text(self.title, variant="title", heading=1),
                    Text(self.description, variant="muted",
                         visible=self.description != ""),
                    Wrap(
                        Tag(self.duration, tone="neutral", icon="clock",
                            visible=self.duration != ""),
                        Tag("Round trip", tone="info", icon="repeat",
                            visible=self.loop),
                        Tag(self.price, tone="success", icon="cash",
                            visible=self.price != ""),
                        spacing=8, run_spacing=8,
                    ),
                    gap=8,
                ),
                self.guide_row(),
                self.route_map(),
                self.stops_header(),
                self.stops_body(),
                Container(
                    Row(
                        Icon("repeat", size=20),
                        Text(f"Round trip: the tour ends back at stop 1, "
                             f"{self.first_title}."),
                        align="center", gap=8,
                    ),
                    variant="card", padding=16,
                    visible=self.loop and len(self.stops) > 1,
                ),
                self.contact_card(),
                Modal(
                    self.contact_options(),
                    open=self.contacting, on_close=self.close_contact,
                    title="Contact the guide",
                ),
                gap=24,
            )

    def guide_row(self):
        return Row(
            self.avatar(),
            Expanded(
                Column(
                    Text("Your guide", variant="caption"),
                    Text(self.guide_name, weight="semibold"),
                    gap=4,
                ),
            ),
            # The big button sits at the end of the tour; this one keeps the
            # contact in sight before the traveller scrolls.
            Button("Contact", variant="outline-gray", icon="message",
                   on_click=self.open_contact,
                   visible=self.can_contact),
            align="center", gap=16,
            visible=self.guide_name != "",
        )

    def avatar(self):
        if self.guide_photo[:8] == "https://":
            return Avatar(Image(self.guide_photo, alt="Guide photo"),
                          name=self.guide_name, size="lg")
        else:
            return Avatar(name=self.guide_name, size="lg")

    def route_map(self):
        return Container(
            Column(
                Row(
                    Icon("route", size=20),
                    Text("Route", variant="heading"),
                    Spacer(),
                    Text(self.map_caption, variant="muted"),
                    align="center", gap=8,
                ),
                Canvas(
                    Path(points=self.map_points, stroke=ROUTE_TRAIL, width=4,
                         smooth=True),
                    Ellipse(x=RING_CENTRE, y=self.ring_cy, rx=self.ring_rx,
                            ry=self.ring_ry, stroke=ROUTE_TRAIL, width=4),
                    Circle(x=self.start_x, y=self.start_y, r=self.start_ring,
                           stroke=ROUTE_COLOUR, width=2),
                    *[Circle(x=m["x"], y=m["y"], r=15, fill=ROUTE_COLOUR)
                      for m in self.map_markers],
                    *[CanvasText(f"{m['number']}", x=m["x"], y=m["y"] + 5,
                                 fill=MARKER_TEXT,
                                 font="600 14px sans-serif", align="center")
                      for m in self.map_markers],
                    *[CanvasText(m["label"], x=m["lx"], y=m["y"] + 5,
                                 fill=LABEL_COLOUR, font="14px sans-serif",
                                 align=m["align"])
                      for m in self.map_markers],
                    width=MAP_WIDTH, height=self.map_height,
                ),
                gap=16, align="center",
            ),
            variant="card", padding=24,
            # A map of one stop says nothing: draw it from two stops on.
            visible=len(self.stops) > 1,
        )

    def stops_header(self):
        return Row(
            Expanded(Text("Stops", variant="heading")),
            self.layout_picker(),
            align="center", gap=16,
            visible=len(self.stops) > 0,
        )

    def layout_picker(self):
        if self.timeline_on:
            return ToggleGroup(
                ToggleButton(Icon("photo"), Text("Steps"),
                             value="timeline"),
                ToggleButton(Icon("list"), Text("List"), value="list"),
                ToggleButton(Icon("layout-grid"), Text("Gallery"),
                             value="gallery"),
                value=self.layout, on_change=self.set_layout,
                label="Show the stops as", size="sm",
            )
        else:
            return ToggleGroup(
                ToggleButton(Icon("list"), Text("List"), value="list"),
                ToggleButton(Icon("layout-grid"), Text("Gallery"),
                             value="gallery"),
                value=self.layout, on_change=self.set_layout,
                label="Show the stops as", size="sm",
            )

    def stops_body(self):
        if self.layout == "timeline":
            return self.timeline()
        elif self.layout == "gallery":
            return Wrap(*[self.gallery_card(s) for s in self.stops],
                        spacing=16, run_spacing=16)
        else:
            return Column(*[self.stop_card(s) for s in self.stops], gap=24)

    # --- Steps view (named "timeline" in code) ---------------------------

    def timeline(self):
        # A strip wider than the page that scrolls sideways and snaps to
        # each card. Every item carries its own piece of the rail, so the
        # pieces join into one line across the strip.
        return Column(
            Container(
                Row(*[self.timeline_item(s) for s in self.stops],
                    gap=0, align="start"),
                style={"overflowX": "auto", "overscrollBehaviorX": "contain",
                       "scrollSnapType": "x mandatory",
                       "paddingBottom": "var(--space-md)"},
                role="region", aria_label="Steps",
            ),
            Text("Scroll sideways to follow the tour.", variant="caption",
                 visible=len(self.stops) > 1),
            gap=8,
        )

    def timeline_item(self, s):
        return Container(
            Column(
                Row(
                    self.rail_before(s),
                    Tag(f"{s['number']}", tone="accent", fill="filled"),
                    self.rail_after(s),
                    align="center", gap=8,
                ),
                self.timeline_card(s),
                gap=16,
            ),
            width=296,
            style={"flexShrink": "0", "scrollSnapAlign": "start",
                   "paddingInline": "var(--space-sm)"},
            key=f"step-{s['number']}",
        )

    def rail_before(self, s):
        if s["first"]:
            return Expanded(Container(height=2))
        else:
            return Expanded(Container(
                height=2,
                style={"background": "var(--color-brand-primary)"}))

    def rail_after(self, s):
        if s["last"]:
            return Expanded(Container(height=2))
        else:
            return Expanded(Container(
                height=2,
                style={"background": "var(--color-brand-primary)"}))

    def timeline_card(self, s):
        # Four layers: the media fills the card edge to edge; over its lower
        # part a blurred band fades in, then a darkening gradient; the
        # words sit on top. Hovering the card lifts it, zooms the photo a
        # little and makes the blur and the dark band stronger.
        return Container(
            Stack(
                self.timeline_media(s),
                Positioned(
                    Container(
                        height=220,
                        style={
                            "maskImage": "linear-gradient(to top, "
                                         "var(--color-black) 45%, "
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
                        height=260,
                        style={
                            "background": "linear-gradient(to top, "
                                          "color-mix(in srgb, "
                                          "var(--color-black) 92%, "
                                          "transparent) 0%, "
                                          "color-mix(in srgb, "
                                          "var(--color-black) 60%, "
                                          "transparent) 45%, "
                                          "transparent 100%)",
                            "transition": "opacity 0.3s ease",
                            ":rest": {"opacity": "0.75"},
                            ":group-hover": {"opacity": "1"},
                        },
                    ),
                    left=0, right=0, bottom=0,
                ),
                Positioned(
                    Container(
                        Column(
                            Text(s["title"], variant="heading",
                                 style={"color": "var(--color-white)"}),
                            Text(s["short"], variant="caption",
                                 style={"color": "color-mix(in srgb, "
                                                 "var(--color-white) 80%, "
                                                 "transparent)"},
                                 visible=s["short"] != ""),
                            self.timeline_link(s),
                            gap=4, align="start",
                        ),
                        padding=16,
                    ),
                    left=0, right=0, bottom=0,
                ),
            ),
            width=280, height=380, group=True,
            style={
                "overflow": "hidden", "position": "relative",
                "borderRadius": "var(--radius-lg)",
                "background": "var(--color-surface-sunken)",
                "transition": "transform 0.3s ease, box-shadow 0.3s ease",
                ":rest": {"transform": "none", "boxShadow": "var(--shadow-sm)"},
                ":hover": {"transform": "translateY(-4px)",
                           "boxShadow": "var(--shadow-lg)"},
            },
        )

    def timeline_media(self, s):
        if s["kind"] == "image":
            return Image(s["media"], alt=s["title"], width="100%", height=380,
                         fit="cover",
                         style={"display": "block",
                                "transition": "transform 0.5s ease",
                                ":rest": {"transform": "scale(1)"},
                                ":group-hover": {"transform": "scale(1.06)"}})
        elif s["kind"] == "video":
            return Video(s["media"], width="100%", height=380, autoplay=True,
                         muted=True, loop=True, controls=False)
        else:
            # No photo: a quiet surface with an icon in the upper part,
            # clear of the words at the bottom.
            return Container(
                Center(Icon("player-play" if s["kind"] == "link"
                            else "map-pin", size=40)),
                height=380,
                style={"background": "linear-gradient(to bottom, "
                                     "var(--color-brand-primary-subtle), "
                                     "var(--color-surface-sunken))",
                       "width": "100%", "paddingBottom": "120px"},
            )

    def timeline_link(self, s):
        if s["kind"] == "link":
            return Link("Watch the video", href=s["media"], target="_blank",
                        icon="player-play",
                        style={"color": "var(--color-white)"})
        else:
            return Text("", visible=False)

    def gallery_card(self, s):
        # Two tiles side by side on a wide page, one per row on a phone.
        return Container(
            Column(
                self.thumbnail(s),
                Tag(f"Stop {s['number']}", tone="accent", icon="map-pin"),
                Text(s["title"], weight="semibold"),
                Text(s["short"], variant="muted",
                     visible=s["short"] != ""),
                gap=8, align="start",
            ),
            variant="card", padding=16, width=332,
            style={"@compact": {"width": "100%"}},
            key=f"tile-{s['number']}",
        )

    def thumbnail(self, s):
        if s["kind"] == "image":
            return Image(s["media"], alt=s["title"], height=180, radius=8)
        elif s["kind"] == "video":
            return Video(s["media"], controls=True)
        elif s["kind"] == "link":
            return Link("Watch the video", href=s["media"], target="_blank",
                        icon="player-play")
        else:
            return Text("", visible=False)

    def stop_card(self, s):
        return Container(
            Column(
                Row(
                    Tag(f"Stop {s['number']}", tone="accent", icon="map-pin"),
                    align="center",
                ),
                Text(s["title"], variant="heading"),
                Text(s["description"], visible=s["description"] != ""),
                self.media(s),
                gap=16,
            ),
            variant="card", padding=24, key=f"stop-{s['number']}",
        )

    def media(self, s):
        if s["kind"] == "image":
            return Image(s["media"], alt=s["title"], height=260, radius=8)
        elif s["kind"] == "video":
            return Video(s["media"], controls=True)
        elif s["kind"] == "link":
            return Link("Watch the video", href=s["media"], target="_blank",
                        icon="player-play")
        else:
            return Text("", visible=False)

    def contact_card(self):
        if self.book_open:
            # Booking is the page's main action; contacting stays beside it.
            return Container(
                Column(
                    Text("Ready to go?", variant="heading"),
                    Text("Pick a day and a time that suit you. The guide "
                         "confirms your booking.", variant="muted"),
                    Button("Book this tour", size="lg", icon="calendar-check",
                           full_width=True, on_click=self.open_booking),
                    Button("Contact the guide", variant="outline-gray",
                           icon="message", full_width=True,
                           on_click=self.open_contact,
                           visible=self.can_contact),
                    gap=16,
                ),
                variant="card", padding=24,
            )
        elif not self.can_contact:
            return EmptyState(
                "address-book", "No contact details yet",
                "Add a phone number or an email in My profile, and a "
                "\"Contact the guide\" button appears here.",
                Button("Add contact details", variant="outline-gray",
                       icon="user-circle", on_click=self.open_profile),
            )
        else:
            return Container(
                Column(
                    Text("Ready to go?", variant="heading"),
                    Text(f"Book this tour or ask a question to "
                         f"{self.guide_name}.", variant="muted",
                         visible=self.guide_name != ""),
                    Button("Contact the guide", size="lg", icon="message",
                           full_width=True, on_click=self.open_contact),
                    gap=16,
                ),
                variant="card", padding=24,
            )

    def contact_options(self):
        return Column(
            Row(
                Icon("phone", size=20),
                Expanded(Link(self.phone, href=self.phone_href)),
                Button("", icon="copy", variant="ghost-gray", size="sm",
                       aria_label="Copy the phone number",
                       on_click=self.copy_phone),
                align="center", gap=8,
                visible=self.phone_href != "",
            ),
            Row(
                Icon("mail", size=20),
                Expanded(Link(self.email_address, href=self.email_href)),
                Button("", icon="copy", variant="ghost-gray", size="sm",
                       aria_label="Copy the email address",
                       on_click=self.copy_email),
                align="center", gap=8,
                visible=self.email_href != "",
            ),
            Divider(visible=self.msg_table != ""
                    and (self.phone_href != "" or self.email_href != "")),
            self.message_form(),
            gap=16,
        )

    def message_form(self):
        if self.msg_table == "":
            return Text("", visible=False)
        elif self.msg_sent:
            return Column(
                Row(Icon("circle-check", size=20),
                    Text("Message sent. The guide will answer you soon.",
                         weight="medium"),
                    align="center", gap=8),
                Button("Write another message", variant="link-gray",
                       on_click=self.write_again),
                gap=8, align="start",
            )
        else:
            return Column(
                Text("Send a message", variant="heading"),
                Input(TextArea(value=self.msg_text,
                               on_change=self.set_msg_text, rows=4,
                               placeholder="Your question about this "
                                           "tour..."),
                      label="Message"),
                Input(TextInput(value=self.msg_name,
                                on_change=self.set_msg_name,
                                placeholder="Your full name",
                                autocomplete="name"),
                      label="Name"),
                Wrap(
                    Input(TextInput(value=self.msg_email,
                                    on_change=self.set_msg_email,
                                    type="email",
                                    placeholder="you@example.com",
                                    autocomplete="email"),
                          label="Email"),
                    Input(TextInput(value=self.msg_phone,
                                    on_change=self.set_msg_phone, type="tel",
                                    placeholder="+243 970 000 000",
                                    autocomplete="tel"),
                          label="Phone (optional)"),
                    spacing=16, run_spacing=16,
                ),
                Row(Spacer(), self.send_button()),
                gap=16,
            )

    def write_again(self):
        self.msg_sent = False

    def send_button(self):
        if self.msg_sending:
            return Button("Sending...", disabled=True)
        else:
            return Button("Send message", icon="send",
                          on_click=self.send_message)
