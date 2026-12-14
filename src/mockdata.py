"""Deterministic offline package for --mock smoke runs. Clearly labelled MOCK.
Never uploaded, never marks the ledger."""

def mock_package(topic):
    scenes = [
        {"narration": "MOCK TEST. Beneath the desert sand lies a city that maps forgot, "
                      "and its empty streets still ask one question: where did everybody go?",
         "visual_type": "establishing", "image_prompt": "buried ancient city in desert at dusk",
         "on_screen_text": "MOCK TEST — NOT FOR UPLOAD", "animation": "zoom_in",
         "transition": "crossfade", "sfx": "wind"},
        {"narration": "Historians believe the city grew rich on trade, because its warehouses "
                      "once held grain, bronze, and glass from three continents.",
         "visual_type": "map", "image_prompt": "ancient trade routes map",
         "on_screen_text": "Trade crossroads", "animation": "pan_right",
         "transition": "crossfade", "sfx": "paper"},
        {"narration": "Then the river changed course. Within one generation, the fields "
                      "cracked, the wells failed, and the markets went silent.",
         "visual_type": "timeline", "image_prompt": "river drying timeline",
         "on_screen_text": "The river moves", "timeline_dates": ["1200 BC", "1150 BC"],
         "animation": "zoom_out",
         "transition": "dip", "sfx": "wind"},
        {"narration": "Legend says a curse emptied the streets in a single night. The "
                      "evidence says something slower, and far more human.",
         "visual_type": "quote", "image_prompt": "carved stone inscription",
         "on_screen_text": "Legend vs evidence", "animation": "pan_left",
         "transition": "crossfade", "sfx": "bells"},
        {"narration": "Excavators found coins dated decades after the supposed fall, proof "
                      "that families stayed, adapted, and only slowly drifted away.",
         "visual_type": "artefact", "image_prompt": "ancient coins and pottery shards in excavated soil",
         "on_screen_text": "A slow goodbye", "animation": "zoom_in",
         "transition": "crossfade", "sfx": "none"},
        {"narration": "Today the ruins remind us that empires rarely die in a day. They "
                      "fade, one empty street at a time. Subscribe for more buried history.",
         "visual_type": "chapter", "image_prompt": "ruins at sunrise",
         "on_screen_text": "What it means today", "animation": "zoom_out",
         "transition": "dip", "sfx": "wind"},
    ]
    return {
        "topic": topic, "mock": True, "llm_provider": "mock",
        "chapters": ["The City Beneath the Sand", "Riches of the Trade Roads",
                     "The River That Left", "Legend Versus Evidence", "What It Means Today"],
        "sources": ["Mock source A (offline smoke test)", "Mock source B (offline smoke test)"],
        "seo": {"title": "MOCK: The City the Desert Swallowed",
                "hook_summary": "A mock documentary package used only to smoke-test the pipeline offline.",
                "tags": ["history documentary", "mock test"],
                "thumbnail_question": "WHERE DID THEY GO?",
                "thumbnail_context": "THE CITY THE DESERT SWALLOWED",
                "thumbnail_era": "c. 1200 BC",
                "thumbnail_variants": [
                    {"question": "WHERE DID THEY GO?", "context": "THE CITY THE DESERT SWALLOWED", "era": "c. 1200 BC"},
                    {"question": "WHO BURIED IT?", "context": "EMPTY STREETS, NO ANSWERS", "era": "c. 1200 BC"},
                    {"question": "VANISHED IN ONE NIGHT?", "context": "LEGEND OR EVIDENCE?", "era": "c. 1200 BC"}],
                "thumbnail_text": "WHERE DID THEY GO?"},
        "scenes": scenes,
    }
