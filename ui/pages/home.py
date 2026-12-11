"""My itineraries: the guide's dashboard. Milestone 3 fills it with one card
per itinerary; for now it points the guide to the profile and to creation."""
from workpeg.ui import (
    App, Padding, Column, Button, biz_url, navigate, set_title, store,
)

from components import EmptyState, PageHeader


class HomePage(App):
    def on_mount(self):
        store.page_title = "My itineraries"
        set_title("My itineraries")

    def open_create(self):
        navigate(biz_url("/create"))

    def open_profile(self):
        navigate(biz_url("/profile"))

    def build(self):
        return Padding(
            Column(
                PageHeader(
                    "My itineraries",
                    "Your tours, ready to share with a single link.",
                    Button("My profile", variant="outline-gray",
                           icon="user-circle", on_click=self.open_profile),
                ),
                EmptyState(
                    "route", "No itineraries yet",
                    "Create your first tour: stops, photos and a contact "
                    "button.",
                    Button("New itinerary", icon="plus",
                           on_click=self.open_create),
                ),
                gap=24,
            ),
            all=24,
        )
