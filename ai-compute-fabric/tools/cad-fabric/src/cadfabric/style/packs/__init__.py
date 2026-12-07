"""Pluggable Domain Styling Packs (`packs/`) for `cadfabric style`."""
import importlib

MOTO_ARCHETYPES = {
    "sport_touring_nt1100": "Honda NT1100 DCT ES 2027 — Metrology-Calibrated Class-A Master-Surface Sport-Tourer",
    "adv_rally": "Adventure Rally Tower — High Beak, Tall Dakar Screen & Crash-Bar Shrouds",
    "supersport": "Full-Fairing Supersport — Twin Ram-Air Nose, Biplane Aero Winglets & High Tail",
    "naked_streetfighter": "Aggressive Streetfighter — Low Predator Mask, Sharp Radiator Shrouds & Belly Pan",
    "urban_scooter_ev": "Step-Through Urban EV Scooter — Leg Shield, Floorboard & Integrated Rear Body",
}


def __getattr__(name: str):
    if name == "build_nt1100_class_a_project":
        return importlib.import_module(".moto", __name__).build_nt1100_class_a_project
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["MOTO_ARCHETYPES", "build_nt1100_class_a_project"]

