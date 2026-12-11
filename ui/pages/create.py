"""New itinerary. Milestone 2 brings the form and its stops."""
from workpeg.ui import (
    App, Padding, Column, Button, biz_url, navigate, set_title, store,
)

from components import EmptyState, PageHeader


class CreatePage(App):
    def on_mount(self):
        store.page_title = "New itinerary"
        set_title("New itinerary")

    def back(self):
        navigate(biz_url("/"))

    def build(self):
        return Padding(
            Column(
                PageHeader(
                    "New itinerary",
                    "The title, description and stops of your tour.",
                    Button("Back", variant="ghost-gray", icon="arrow-left",
                           on_click=self.back),
                ),
                EmptyState(
                    "tools", "Coming soon",
                    "The itinerary form arrives in the next milestone.",
                    Button("See my itineraries", variant="outline-gray",
                           on_click=self.back),
                ),
                gap=24,
            ),
            all=24,
        )
