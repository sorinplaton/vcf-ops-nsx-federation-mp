#!/usr/bin/env python3
"""Draw the concept diagram of docs/INSTALL-QUICK.md, in English and French: what each image holds and where it goes.

Writes docs/img/quick-install-concept.svg and docs/img/quick-install-concept.fr.svg. The numbers of the diagram are
the steps of the guide. No dependency."""
import html, os

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "img")
L = {
 "en": dict(title="NSX Federation pack: what each image holds and where it goes",
   hub="Docker Hub", hub2="the published release", before="before this guide",
   nsx="NSX managers", nsx2="Global and Local",
   host="Linux host", host2="Docker and python3", pak_out=".pak, taken out", repack=["repack.py changes", "the address inside"], site="_site.pak, to install",
   art="Your Artifactory", pimg="Pack image", pimg2="three files, never run", p=[".pak, the pack file", "repack.py", "SHA256SUMS"],
   aimg="Adapter image", aimg2="the program that runs", a=["adapter code", "Python", "Linux libraries"],
   cp="Cloud proxy", cp2="its own OS and kernel", engine="Docker engine", run="Adapter", run2="running container",
   ops="VCF Operations", ops2=["pack installed: dashboards,", "alerts, address of the adapter"],
   legend="The numbers are the steps of this guide. The adapter, in blue, never travels inside the pack.",
   f0="Before this guide: both images are copied from Docker Hub into your Artifactory, by digest.",
   f=["The Linux host pulls the pack image and takes the pack file and repack.py out of it.",
      "repack.py writes the address of your Artifactory into the pack. The digest of the adapter image stays.",
      "Each cloud proxy pulls the adapter image from your Artifactory, by its digest.",
      "In a browser, you upload the rewritten pack, _site.pak, and VCF Operations installs it.",
      "You create the account. VCF Operations tells the cloud proxy which image to run, and the adapter starts.",
      "The adapter reads the NSX managers, read-only. Its data goes to VCF Operations through the cloud proxy."]),
 "fr": dict(title="Pack NSX Federation : ce que contient chaque image et où elle va",
   hub="Docker Hub", hub2="la version publiée", before="avant ce guide",
   nsx="Managers NSX", nsx2="Global et Local",
   host="Hôte Linux", host2="Docker et python3", pak_out=".pak sorti de l'image", repack=["repack.py change", "l'adresse à l'intérieur"], site="_site.pak à installer",
   art="Votre Artifactory", pimg="Image du pack", pimg2="trois fichiers, jamais exécutée", p=[".pak, fichier du pack", "repack.py", "SHA256SUMS"],
   aimg="Image de l'adaptateur", aimg2="le programme qui s'exécute", a=["code de l'adaptateur", "Python", "bibliothèques Linux"],
   cp="Proxy cloud", cp2="son propre OS et son noyau", engine="Moteur Docker", run="Adaptateur", run2="conteneur en exécution",
   ops="VCF Operations", ops2=["pack installé : tableaux de bord,", "alertes, adresse de l'adaptateur"],
   legend="Les numéros sont les étapes de ce guide. L'adaptateur, en bleu, ne voyage jamais dans le pack.",
   f0="Avant ce guide : les deux images sont copiées de Docker Hub vers votre Artifactory, par leur digest.",
   f=["L'hôte Linux récupère l'image du pack et en sort le fichier du pack et repack.py.",
      "repack.py écrit l'adresse de votre Artifactory dans le pack. Le digest de l'image de l'adaptateur reste.",
      "Chaque proxy cloud récupère l'image de l'adaptateur dans votre Artifactory, par son digest.",
      "Dans un navigateur, vous envoyez le pack réécrit, _site.pak, et VCF Operations l'installe.",
      "Vous créez le compte. VCF Operations indique au proxy cloud l'image à exécuter, et l'adaptateur démarre.",
      "L'adaptateur lit les managers NSX, en lecture seule. Ses données vont à VCF Operations par le proxy cloud."]),
}
INK, MUTED, LINE, SOFT = "#18212b", "#5a6675", "#c9d1db", "#f3f6fa"
BLUE, BLUE_SOFT = "#0b5cad", "#e8f1fb"
e = html.escape
MONO = 'font-family="ui-monospace,Menlo,Consolas,monospace"'
DASH = 'stroke-dasharray="6 5"'
D = 46                                                   # the drawing starts under the title
def box(x, y, w, h, title=None, sub=None, hot=False, centre=False, size=16):
    o = f'<rect x="{x}" y="{y+D}" width="{w}" height="{h}" rx="9" fill="{BLUE_SOFT if hot else "#ffffff"}" stroke="{BLUE if hot else LINE}" stroke-width="{2 if hot else 1.5}"/>'
    tx, anchor = (x + w / 2, ' text-anchor="middle"') if centre else (x + 18, "")
    ty = y + D + (h / 2 - 2 if centre else 28)
    if title: o += f'<text x="{tx}" y="{ty}" font-size="{size}" font-weight="600" fill="{BLUE if hot else INK}"{anchor}>{e(title)}</text>'
    if sub: o += f'<text x="{tx}" y="{ty+19}" font-size="12.5" fill="{MUTED}"{anchor}>{e(sub)}</text>'
    return o
def chip(x, y, w, text, hot=False, h=28):
    return (f'<rect x="{x}" y="{y+D}" width="{w}" height="{h}" rx="5" fill="{"#ffffff" if hot else SOFT}" stroke="{BLUE if hot else LINE}"/>'
            f'<text x="{x+10}" y="{y+D+h/2+4}" font-size="11.8" fill="{INK}" {MONO}>{e(text)}</text>')
def arrow(points, n=None, bx=0, by=0, dashed=False):
    d = "M" + " L".join(f"{x},{y+D}" for x, y in points)
    o = f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="2" {DASH if dashed else ""} marker-end="url(#a)"/>'
    if n: o += badge(n, bx, by + D)
    return o
def badge(n, x, y, r=12):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{INK}"/><text x="{x}" y="{y+4.5}" font-size="13" font-weight="700" fill="#fff" text-anchor="middle">{n}</text>'
def svg(lang):
    t = L[lang]; W, H = 1100, 880
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="system-ui,-apple-system,Segoe UI,Arial,sans-serif" role="img" aria-label="{e(t["title"])}">',
         f'<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker></defs>',
         f'<rect width="{W}" height="{H}" rx="14" fill="#ffffff" stroke="{LINE}"/>',
         f'<text x="28" y="40" font-size="20" font-weight="600" fill="{INK}">{e(t["title"])}</text>']
    # the flows first, so that the boxes and the badges sit on top of the line ends
    o.append(arrow([(550, 104), (550, 168)], dashed=True))                    # Docker Hub -> Artifactory, before the guide
    o.append(f'<text x="566" y="{140+D}" font-size="12.5" fill="{MUTED}">{e(t["before"])}</text>')
    o.append(arrow([(320, 290), (252, 290)], 1, 286, 290))                    # pack image -> Linux host
    o.append(arrow([(780, 290), (848, 290)], 3, 814, 290))                    # adapter image -> cloud proxy
    o.append(arrow([(140, 390), (140, 468)], 4, 140, 428))                    # rewritten pack -> VCF Operations
    o.append(arrow([(250, 515), (960, 515), (960, 392)], 5, 605, 515))        # VCF Operations -> cloud proxy
    o.append(arrow([(960, 190), (960, 106)], 6, 960, 148))                    # adapter -> NSX
    # row 1
    o.append(box(450, 24, 200, 80, t["hub"], t["hub2"], centre=True))
    o.append(box(860, 24, 200, 80, t["nsx"], t["nsx2"], centre=True))
    # Linux host, with step 2 inside it
    o.append(box(30, 190, 220, 200, t["host"], t["host2"]))
    o.append(chip(48, 250, 184, t["pak_out"]))
    o.append(arrow([(70, 278), (70, 342)], 2, 70, 310))
    for i, line in enumerate(t["repack"]):
        o.append(f'<text x="92" y="{306+D+i*16}" font-size="12.5" fill="{MUTED}">{e(line)}</text>')
    o.append(chip(48, 344, 184, t["site"]))
    # Artifactory and its two images
    o.append(f'<rect x="320" y="{170+D}" width="460" height="220" rx="11" fill="{SOFT}" stroke="{INK}" stroke-width="1.5"/>')
    o.append(f'<text x="338" y="{194+D}" font-size="12" font-weight="600" fill="{MUTED}" letter-spacing=".08em">{e(t["art"].upper())}</text>')
    o.append(box(338, 206, 204, 168, t["pimg"], t["pimg2"]))
    o.append(box(558, 206, 204, 168, t["aimg"], t["aimg2"], hot=True))
    for i in range(3):
        o.append(chip(354, 264 + i * 34, 172, t["p"][i])); o.append(chip(574, 264 + i * 34, 172, t["a"][i], hot=True))
    # cloud proxy, with the running adapter
    o.append(box(850, 190, 220, 200, t["cp"], t["cp2"]))
    o.append(f'<rect x="866" y="{252+D}" width="188" height="122" rx="6" fill="{SOFT}" stroke="{LINE}"/>')
    o.append(f'<text x="880" y="{273+D}" font-size="12.5" fill="{MUTED}">{e(t["engine"])}</text>')
    o.append(box(880, 286, 160, 72, t["run"], t["run2"], hot=True, centre=True))
    # VCF Operations
    o.append(box(30, 470, 220, 90, t["ops"]))
    for i, line in enumerate(t["ops2"]):
        o.append(f'<text x="48" y="{518+D+i*17}" font-size="12.5" fill="{MUTED}">{e(line)}</text>')
    # legend
    o.append(f'<text x="28" y="648" font-size="13.5" font-weight="600" fill="{INK}">{e(t["legend"])}</text>')
    o.append(f'<path d="M28,678 L52,678" stroke="{INK}" stroke-width="2" stroke-dasharray="6 5"/><text x="60" y="682.5" font-size="12.8" fill="{INK}">{e(t["f0"])}</text>')
    for i, line in enumerate(t["f"]):
        y = 706 + i * 28
        o.append(badge(i + 1, 40, y, 11)); o.append(f'<text x="60" y="{y+4.5}" font-size="12.8" fill="{INK}">{e(line)}</text>')
    o.append("</svg>")
    return "\n".join(o) + "\n"
for lang in L:
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, f"quick-install-concept.{lang}.svg".replace(".en.", ".")), "w", encoding="utf-8").write(svg(lang))
