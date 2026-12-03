"""Konstanten und Standardwerte von Bindify: Güten, Formate, Standard-Optionen, Stehend-Kamera/-Lichter, Klappen.
Reine Daten (kein Rendern, keine Dateien): `bindify.buch`, `bindify.renderer`, `anordnung` und die Oberflächen lesen sie hier."""
import math
import os
import sys

from buchgeometrie import (COVER_MATERIAL_STANDARD, GRAMMATUR_STANDARD, GRAUTON_STANDARD, OBERFLAECHE_STANDARD,
                           PAPIERTON_STANDARD)

# Als PyInstaller-App liegen mitgelieferte Dateien im entpackten Bundle (sys._MEIPASS).
HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # Projektwurzel bzw. Bundle
SCENE_SCRIPT = os.path.join(HERE, "blender_szene.py")
MM_PER_PT = 25.4 / 72.0

QUALITY = {  # Name: (Breite px, Samples, Textur-dpi)
    "Vorschau": (1500, 48, 150),
    "Hoch": (4000, 256, 300),
    "Maximal": (6000, 512, 400),
}
EXPORT_FORMATE = {"PNG": ".png", "JPEG": ".jpg", "TIFF": ".tif", "WebP": ".webp", "AVIF": ".avif", "PDF": ".pdf"}
PIXEL_MIN, PIXEL_MAX = 500, 12000
ENDUNG_FORMAT = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".tif": "TIFF", ".tiff": "TIFF",
                 ".webp": "WebP", ".avif": "AVIF", ".pdf": "PDF"}
_ENDUNG_FORMAT = ENDUNG_FORMAT   # alter Name
FILMKORN = ("auto", "aus", "dezent", "stark")
DEFAULTS = dict(background="black", thickness_mm=None, imperfection=1.0, bow_mm=4.0, gutter=1.0, loose=1.0,
                overhang_mm=0.0, margin=None, seed=7, exposure=0.0, quality="Hoch", pixels=None, jpeg_quality=95,
                look="repro", filmkorn="auto", cam_tilt=55.0, cam_turn=0.0, fstop=8.0, light_side="left",
                light_height=30.0, light_az=15.0, fill=0.25, cover="none", binding="none", thread_rows=5, thread_color="#c0392b", bogen_pro_lage=4, format="3:2",
                edge_lift=None, turn_side="none", turn_amount=0.5, hand=False,
                insert=False, insert_size="A6", insert_color=None, insert_image=None,
                stand_cam=None, stand_lights=None, stand_open=50.0, stand_fan=48.0,
                papierton=PAPIERTON_STANDARD, grammatur=GRAMMATUR_STANDARD, oberflaeche=OBERFLAECHE_STANDARD,
                cover_material=COVER_MATERIAL_STANDARD, cover_staerke=None, cover_farbe=None, cover_ton=GRAUTON_STANDARD,
                cover_motiv=None, klappen="aus", klappen_breite_mm=None, klappen_seite=None, page_map_out=None, frame_fix=False, closed_side="right", druckausgleich=None)
# Stehend: Standardkamera und -lichter (Azimut 0 = auf der Rückenseite, positiv im Uhrzeigersinn von oben)
_HAUPT_W = 12.9 / max(math.sin(math.radians(35.0)), 0.25) ** 0.85   # wie das Hauptlicht im haptischen Look (Höhe 35)
# Freisteller: Schattenfänger in allen Modi. "white_seamless": Hintergrund exakt 255 (Schatten liegt darauf);
# "transparent": Alpha 0 im Hintergrund, Schatten = schwarz mit Alpha (PNG/TIFF/WebP/AVIF).
FREISTELLER = ("white_seamless", "transparent")
ALPHA_FORMATE = (".png", ".tif", ".tiff", ".webp", ".avif")
ALPHA_RAUSCHEN = 8.0 / 255.0   # Alpha darunter gilt als 0 (Schattenausläufer, Denoiser-Reste am Bildrand, bis ~5/255)


def hintergrund_fuer_format(background, ext):
    """JPEG/PDF können keine Transparenz: "transparent" wird dort zu "white_seamless" (auf Weiß identisch, bricht
    keinen Stapel mit gemischten Formaten ab)."""
    return "white_seamless" if background == "transparent" and ext not in ALPHA_FORMATE else background


CLI_HINTERGRUND = {"schwarz": "black", "weiss": "white", "weiss-nahtlos": "white_seamless", "transparent": "transparent"}
BG_ANZEIGE = {"black": "Schwarz", "white": "Weiß", "white_seamless": "Weiß nahtlos", "transparent": "Transparent"}


def transparent_hinweis(hintergruende, ext):
    """Text für die Erfolgsmeldung, wenn „Transparent“ wegen JPEG/PDF zu „Weiß nahtlos“ wurde (sonst leer)."""
    if "transparent" in hintergruende and ext.lower() not in ALPHA_FORMATE:
        return "\nHinweis: JPEG und PDF können keine Transparenz, der Hintergrund ist dort „Weiß nahtlos“."
    return ""




STAND_WEISS = 243.0   # flacher weißer Untergrund im Stehend-Modus (Schattenfänger)
STAND_CAM_DEFAULT = dict(az=12.0, el=20.0, dist=None, lens=70.0)
STAND_LIGHTS_DEFAULT = [
    dict(name="Hauptlicht", az=-35.0, el=35.0, dist=1.4, size=1.4, power=round(_HAUPT_W, 2), on=True),
    dict(name="Aufhellung", az=60.0, el=25.0, dist=1.6, size=1.8, power=round(0.3 * _HAUPT_W, 2), on=True),
    dict(name="Gegenlicht", az=160.0, el=50.0, dist=1.3, size=0.9, power=3.5, on=True),
]
INSERT_MM = {"A6": (105, 148), "A5": (148, 210), "Karte": (100, 210)}
MARGIN = {"repro": 100 / 82, "haptisch": 100 / 65}  # Buchbreite im Bild: 82 % bzw. 65 %

PDF_DPI = 300   # Seitengröße des Export-PDFs: Bildpixel × 72 / 300 pt
KLAPPEN = ("aus", "vorne", "hinten", "beide")
