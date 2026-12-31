"""Screenshot the window pages in a headless browser (demo API) for design review.

    python shoot.py [out_dir]   -> <page>@<scale>x.png for every page at 100% and 150%
Linux uses Chrome's Flatpak, macOS Chrome, Windows Edge (dictado-9nm8); headless, so no window opens.
tools/before_after.py uses SHOTS and shot() too.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
_LIST, _MEETING = "page=ajustes&sec=meetings&keep=list", "page=reuniones/2026-10-05_0915_planering"
KEEP_SHOTS = {"ajustes-guardar-lista": _LIST, "ajustes-guardar-lista-larga": f"{_LIST}&old=many", "ajustes-guardar-lista-vacia": f"{_LIST}&old=0",
              "reunion-voces": f"{_MEETING}&more=1", "reunion-voces-apagadas": f"{_MEETING}&more=1&voices=app",
              "reunion-sin-audio": f"{_MEETING}&audio=deleted"}
SHOTS = {
    "inicio": "page=inicio", "historial": "page=historial", "historial-largo": "page=historial&longdict=1", "ajustes": "page=ajustes",
    "bienvenida": "page=bienvenida&welcome=1",
    **{f"setup-{k}": f"page=bienvenida&welcome=1&sstep={k}{q}" for k, q in
       (("permissions", "&mac=1"), ("models", ""), ("mic", ""), ("shortcut", ""), ("try", ""), ("done", ""))},
    "inicio-version": "page=inicio&update=1",
    "inicio-version-descarga": "page=inicio&update=dl", "inicio-version-lista": "page=inicio&update=ready",
    "inicio-novedades": "page=inicio&new=1", "inicio-novedades-oscuro": "page=inicio&new=1&theme=dark",  # dictado-owyk
    "inicio-novedades-version": "page=inicio&new=1&update=1",
    "inicio-novedades-abierto": "page=inicio&new=1&newopen=1", "inicio-novedades-abierto-oscuro": "page=inicio&new=1&newopen=1&theme=dark",
    "novedades-senala": "page=inicio&new=1&showme=1", "novedades-senala-oscuro": "page=inicio&new=1&showme=1&theme=dark",  # dictado-3zfe
    # Show me on the Auto tags line rings the switch (dictado-ng5i.1: off until turned on)
    "novedades-senala-etiquetas": "page=inicio&new=1&showme=2", "novedades-senala-etiquetas-oscuro": "page=inicio&new=1&showme=2&theme=dark",
    "inicio-version-fallo": "page=inicio&update=failed",  # Install now's steps (dictado-nmo, 9zeo.1)
    # dictado-9zeo.1: the pop-up when it's downloaded, the Installing screen, a call at the press, a stopped download
    "inicio-version-pregunta": "page=inicio&update=ask", "inicio-version-pregunta-oscuro": "page=inicio&update=ask&theme=dark",
    "inicio-version-instalando": "page=inicio&update=installing",
    "inicio-version-instalando-oscuro": "page=inicio&update=installing&theme=dark",
    "inicio-version-llamada": "page=inicio&update=call&tried=1", "inicio-version-error": "page=inicio&update=dlerr",
    # after Install now while it still downloads; the Installing screen waiting for a job; the last Quit couldn't install
    # (still downloading / something busy); Install now with the app stopped (the toast)
    "inicio-version-pulsado": "page=inicio&update=pressed", "inicio-version-instalando-espera": "page=inicio&update=installbusy",
    "inicio-version-cierre-descarga": "page=inicio&update=quitdl", "inicio-version-cierre-ocupado": "page=inicio&update=quitbusy",
    "inicio-version-detenido": "page=inicio&state=stopped&update=stopped&tried=1",
    "ajustes-versiones-descarga": "page=ajustes&sec=general&auto=1",  # Settings > New versions: Download by itself
    "detenido": "page=inicio&state=stopped",
    # dictado-gb25: the app isn't running: Meetings says so with Start, the meeting left mid-way is paused, the sidebar's Start
    "reuniones-detenido": "page=reuniones&state=stopped", "reuniones-detenido-oscuro": "page=reuniones&state=stopped&theme=dark",
    "reunion-pausada": "page=reuniones/2026-10-05_1400_retro&state=stopped", "historial-detenido": "page=historial&state=stopped",
    "cargando": "page=inicio&state=loading",
    "gpu-descarga": "page=inicio&gpurt=downloading", "gpu-fallo": "page=inicio&gpurt=failed",  # dictado-7e1
    # a PC without an NVIDIA card: the small model for dictation (dictado-7t38)
    "setup-models-sin-gpu": "page=bienvenida&welcome=1&sstep=models&nogpu=1", "ajustes-modelos-sin-gpu": "page=ajustes&sec=models&nogpu=1",
    "setup-models-tarjeta-pequena": "page=bienvenida&welcome=1&sstep=models&nogpu=small",  # a 2 GB card (dictado-5d6y)
    "ajustes-modelos-tarjeta-pequena": "page=ajustes&sec=models&nogpu=small",
    # Swedish ticked there: KB-Whisper small offered, unticked (dictado-4w7f.5)
    "setup-models-sin-gpu-sv": "page=bienvenida&welcome=1&sstep=models&nogpu=1&langs=en,sv",
    "ajustes-modelos-sin-gpu-sv": "page=ajustes&sec=models&nogpu=1&langs=en,sv",
    "ajustes-modelos-sin-gpu-sv-kb": "page=ajustes&sec=models&nogpu=1&langs=sv&kb=ready",  # downloaded, Swedish alone: in use
    "ajustes-cambios": "page=ajustes&dirty=1",
    "ajustes-estilos": "page=ajustes&styles=1",  # Style per app, switched on (dictado-h0m)
    # Voice commands and the language card, for an English-only user and one with Spanish added (dictado-607)
    "ajustes-comandos": "page=ajustes&vc=1", "ajustes-comandos-es": "page=ajustes&vc=1&langs=en,es",
    "ajustes-idiomas": "page=ajustes&sec=words", "ajustes-reuniones": "page=ajustes&sec=meetings",
    "ajustes-reuniones-sueco": "page=ajustes&sec=meetings&mlangs=en,sv",  # Swedish for meetings only (dictado-f9wr)
    "ajustes-modelos": "page=ajustes&sec=models",
    "ajustes-ayuda": "page=ajustes&sec=help", "ajustes-idiomas-es": "page=ajustes&sec=words&langs=en,sv,es",
    "ajustes-estilos-sin-comandos": "page=ajustes&styles=1&vc=0",  # the same with Voice commands off on Words (dictado-lrm)
    "ajustes-estilos-oscuro": "page=ajustes&styles=1&theme=dark",  # Style per app in dark (dictado-lrm)
    # Command mode's writing style file (dictado-jq7p): none set, one set, and in dark
    "ajustes-claude": "page=ajustes&sec=dictation&cm=1", "ajustes-claude-estilo": "page=ajustes&sec=dictation&cm=1&cmstyle=1",
    "ajustes-claude-estilo-oscuro": "page=ajustes&sec=dictation&cm=1&cmstyle=1&theme=dark",
    "reuniones": "page=reuniones", "reuniones-vacia": "page=reuniones&rec=0",
    "reunion-directo": "page=reuniones/2026-10-05_1400_retro",
    # what the meeting records (dictado-s1a): your mic silent, the call on another output, and in dark
    "reunion-fuentes-mic": "page=reuniones/2026-10-05_1400_retro&src=mic", "reunion-fuentes-sistema": "page=reuniones/2026-10-05_1400_retro&src=system",
    "reunion-fuentes-oscuro": "page=reuniones/2026-10-05_1400_retro&src=mic&theme=dark",
    "reunion-lista": "page=reuniones/2026-10-05_0915_planering",
    "reunion-cola": "page=reuniones/2026-10-05_1130_podcast",
    "reunion-resumiendo": "page=reuniones/2026-10-04_1600_kund",
    "reunion-reemplazar": "page=reuniones/2026-10-04_1600_kund&replace=1",  # the Replace list offered (dictado-9lo)
    "reunion-reemplazado": "page=reuniones/2026-10-04_1600_kund&replace=1&replaced=1",  # ... and applied, with Undo
    "reunion-sin-invitados": "page=reuniones/2026-10-05_0915_planering&noguests=1&email=1",  # Email participants, no invite (dictado-qxr)
    # tags (dictado-4vms): the chips with one picked, the list before anything is tagged, a meeting's own tags
    "reuniones-etiqueta": "page=reuniones&rtag=Customer%20A", "reuniones-etiqueta-oscuro": "page=reuniones&rtag=Customer%20A&theme=dark",
    "reuniones-sin-etiquetas": "page=reuniones&tags=0",
    "reunion-etiquetas": "page=reuniones/2026-10-05_0915_planering", "reunion-etiquetas-oscuro": "page=reuniones/2026-10-05_0915_planering&theme=dark",
    # auto tags (dictado-fnnr): a tag just added offers the series, a customer tag suggested from the guests, the rules in Settings.
    # Opt-in since dictado-ng5i.1: autotags=on switches the demo on (no rules), autotags=1 on with two rules, =paused off with them
    "reunion-etiqueta-serie": "page=reuniones/2026-10-04_1600_kund&tags=0&autotags=on&offer=1",
    "reunion-etiqueta-serie-oscuro": "page=reuniones/2026-10-04_1600_kund&tags=0&autotags=on&offer=1&theme=dark",
    "reunion-etiqueta-sugerida": "page=reuniones/2026-10-04_1600_kund&tags=0&autotags=on",
    "reunion-etiqueta-sugerida-oscuro": "page=reuniones/2026-10-04_1600_kund&tags=0&autotags=on&theme=dark",
    "ajustes-etiquetas-auto": "page=ajustes&sec=meetings&autotags=1",
    # switched off (dictado-ng5i.1): no suggestion, no offer after a tag is added, the one-line card, the paused rules
    "reunion-etiqueta-sin-auto": "page=reuniones/2026-10-04_1600_kund&tags=0",
    "reunion-etiqueta-sin-auto-oscuro": "page=reuniones/2026-10-04_1600_kund&tags=0&theme=dark",
    "reunion-etiqueta-sin-oferta": "page=reuniones/2026-10-04_1600_kund&tags=0&offer=1",
    "reunion-etiqueta-sin-oferta-oscuro": "page=reuniones/2026-10-04_1600_kund&tags=0&offer=1&theme=dark",
    "ajustes-etiquetas-apagadas": "page=ajustes&sec=meetings&autotags=off",
    "ajustes-etiquetas-apagadas-oscuro": "page=ajustes&sec=meetings&autotags=off&theme=dark",
    "ajustes-etiquetas-pausadas": "page=ajustes&sec=meetings&autotags=paused",
    "ajustes-etiquetas-pausadas-oscuro": "page=ajustes&sec=meetings&autotags=paused&theme=dark",
    # tagging from the list (dictado-ng5i.2): Client call's tag box open with text, + Tag shown on the row above as on hover
    "reuniones-fila-abierta": "page=reuniones&rowtag=2026-10-04_1600_kund",
    "reuniones-fila-abierta-oscuro": "page=reuniones&rowtag=2026-10-04_1600_kund&theme=dark",
    # keep times (dictado-8db4): the list with both kinds, a long one, nothing old yet; the meeting page's voices switch and deleted audio
    **{f"{k}{o}": q + t for o, t in (("", ""), ("-oscuro", "&theme=dark")) for k, q in KEEP_SHOTS.items()},
    "historial-sin-texto": "page=historial&failed=1",  # dictado-las5: a dictation that gave no text, with its Retry
    "historial-editar": "page=historial&hedit=1", "historial-aprender": "page=historial&learn=1",
    "insights": "page=insights&insights=1",
    # dark mode (dictado-u9h)
    **{f"{k}-oscuro": f"{q}&theme=dark" for k, q in (("inicio", "page=inicio"), ("historial", "page=historial"),
       ("ajustes", "page=ajustes"), ("reunion-lista", "page=reuniones/2026-10-05_0915_planering"),
       ("reuniones", "page=reuniones"), ("insights", "page=insights&insights=1"), ("bienvenida", "page=bienvenida&welcome=1"),
       ("ajustes-cambios", "page=ajustes&dirty=1"), ("ajustes-comandos", "page=ajustes&vc=1"),
       ("ajustes-idiomas", "page=ajustes&sec=words"))},
}
TALL = {"ajustes-reuniones-siempre-largo": "page=ajustes&sec=meetings&keep=0&never=0",  # both keep times Forever, no app picked (dictado-8db4)
        "ajustes-reuniones-sin-si-largo": "page=ajustes&sec=meetings&keep=pending", "ajustes-reuniones-largo-oscuro": "page=ajustes&sec=meetings&theme=dark",
        "inicio-largo": "page=inicio", "ajustes-largo": "page=ajustes&dirty=1", "ajustes-frases": "page=ajustes&sc=1", "insights-largo": "page=insights&insights=1",
        "insights-largo-oscuro": "page=insights&insights=1&theme=dark", "ajustes-largo-mac": "page=ajustes&mac=1",
        # each Settings tab, whole (dictado-o955); the old Speech models and Help tabs open General
        "ajustes-dictado-largo": "page=ajustes&sec=dictation", "ajustes-palabras-largo": "page=ajustes&sec=words",
        "ajustes-reuniones-largo": "page=ajustes&sec=meetings", "ajustes-modelos-largo": "page=ajustes&sec=models",
        "ajustes-ayuda-largo": "page=ajustes&sec=help",
        "ajustes-comandos-largo": "page=ajustes&sec=words&styles=1&vc=1"}  # Words > Voice commands, the list open


def shot_cmd(web: Path, query: str, out: Path, size, scale, profile: Path, plat: str = sys.platform) -> list[str]:
    """The browser command that shoots one page. Linux: Chrome's Flatpak, which sees only the folders it is
    given (the web folder, the output's, the profile's); Chrome needs a profile of its own per process."""
    index = (Path(web) / "index.html").as_uri()
    args = ["--headless=new", "--disable-gpu", "--hide-scrollbars",
            f"--force-device-scale-factor={scale}", f"--window-size={size[0]},{size[1]}",
            f"--virtual-time-budget={4500 if 'showme=' in query else 2500}", f"--screenshot={out}"]
    if plat == "win32":
        return [EDGE, *args, f"{index}?demo=1&{query}"]
    args.append(f"--user-data-dir={profile}")
    if plat == "darwin":
        return [MAC_CHROME, *args, f"{index}?demo=1&{query}"]
    return ["flatpak", "run", f"--filesystem={web}:ro", f"--filesystem={Path(out).parent}",
            f"--filesystem={profile}", "com.google.Chrome", *args, f"{index}?demo=1&{query}"]


def shot(web: Path, query: str, out: Path, size=(980, 690), scale=1.0) -> Path:
    """One page of the window in `web` (a folder with index.html) as a PNG."""
    web, out = Path(web).resolve(), Path(out).resolve()
    with tempfile.TemporaryDirectory(prefix="ecoscribe-shot-") as profile:
        subprocess.run(shot_cmd(web, query, out, size, scale, Path(profile)),
                       check=True, capture_output=True, timeout=60)
    return out


if __name__ == "__main__":
    OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else APP / "packaging" / "shots"
    OUT.mkdir(parents=True, exist_ok=True)
    web = APP / "ecoscribe" / "web"
    for scale in (1, 1.5):
        for name, q in SHOTS.items():
            print(shot(web, q, OUT / f"{name}@{scale}x.png", scale=scale).name)
    for name, q in TALL.items():
        print(shot(web, q, OUT / f"{name}@1x.png", size=(980, 1180)).name)
