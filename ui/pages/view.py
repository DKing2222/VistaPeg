"""The shared view of one itinerary: what a traveller sees from the link.

It reads the itinerary row and the guide's profile, then draws the cover,
the stops in order (photo, video file or outside video link) and a large
"Contact the guide" button that offers a call (tel:) or an email (mailto:).

Workpeg only lets signed-in members of the business read its tables, so for
now this page shows data to them, not to anonymous visitors.
"""
from workpeg.ui import (
    App, State, Padding, Column, Row, Container, ConstrainedBox, Expanded,
    Text, Button, Image, Video, Link, Avatar, Tag, Modal, biz_url, json,
    navigate, route, set_title, store, workpeg,
)

from components import EmptyState, ErrorState, LoadingState

ITINERARIES = "vistapeg_itineraries"
PROFILE = "vistapeg_profile"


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
            self.error = ""
        except Exception as e:
            self.error = e.message
        self.loading = False

    def show(self, row):
        self.title = row["data"]["title"]
        self.description = row["data"].get("description", "")
        self.cover = row["data"].get("cover_url", "")
        set_title(self.title)
        store.page_title = self.title
        raw = row["data"].get("stops", "")
        saved = json.loads(raw) if raw else []
        stops = []
        number = 1
        for s in saved:
            media = s.get("media", "")
            stops.append({"number": number, "title": s.get("title", ""),
                          "description": s.get("description", ""),
                          "media": media, "kind": self.kind_of(media)})
            number += 1
        self.stops = stops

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
        self.phone = data.get("phone", "").strip()
        # The profile only accepts digits, spaces and a leading "+"; a
        # tel: link takes the number without its spaces.
        digits = "".join([ch for ch in self.phone if ch != " "])
        self.phone_href = f"tel:{digits}" if digits != "" else ""
        self.email_address = data.get("email", "").strip()
        self.email_href = (f"mailto:{self.email_address}"
                           if self.email_address != "" else "")

    async def retry(self):
        self.loading = True
        self.error = ""
        await self.load()

    def open_contact(self):
        self.contacting = True

    def close_contact(self):
        self.contacting = False

    def back(self):
        navigate(biz_url("/"))

    def open_profile(self):
        navigate(biz_url("/profile"))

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
                    gap=8,
                ),
                self.guide_row(),
                Column(*[self.stop_card(s) for s in self.stops], gap=24),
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
                   visible=self.phone_href != "" or self.email_href != ""),
            align="center", gap=16,
            visible=self.guide_name != "",
        )

    def avatar(self):
        if self.guide_photo[:8] == "https://":
            return Avatar(Image(self.guide_photo, alt="Guide photo"),
                          name=self.guide_name, size="lg")
        else:
            return Avatar(name=self.guide_name, size="lg")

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
        if self.phone_href == "" and self.email_href == "":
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
            Link(f"Call {self.phone}", href=self.phone_href, icon="phone",
                 visible=self.phone_href != ""),
            Link(f"Email {self.email_address}", href=self.email_href,
                 icon="mail", visible=self.email_href != ""),
            gap=16,
        )
