"""The shared view of one itinerary. Milestone 4 draws it."""
from workpeg.ui import (
    App, State, Padding, Column, Button, biz_url, navigate, route, set_title,
    store,
)

from components import EmptyState


class ViewPage(App):
    itinerary_id = State("")

    def on_mount(self):
        store.page_title = "Preview"
        set_title("Itinerary preview")
        # route.* is a live read of the URL: capture it before any await.
        self.itinerary_id = route.itinerary_id

    def back(self):
        navigate(biz_url("/"))

    def build(self):
        return Padding(
            Column(
                EmptyState(
                    "eye", "Preview coming soon",
                    "The shared itinerary page arrives in milestone 4.",
                    Button("See my itineraries", variant="outline-gray",
                           on_click=self.back),
                ),
                gap=24,
            ),
            all=24,
        )
