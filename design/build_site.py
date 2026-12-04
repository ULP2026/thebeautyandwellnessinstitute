"""Build the deployable pages from the design-canvas bundle exports.

Each export in design/canvas/ becomes one page. Media (images, video) leave
the inline manifest and are served from assets/site/, named by content hash
so the immutable cache header on /assets is safe. Fonts and scripts stay
inline. Links between the exports are rewritten to clean URLs.

Usage, from the repo root:
  python3 design/build_site.py
"""
import base64, gzip, hashlib, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANVAS = os.path.join(ROOT, 'design', 'canvas')
HERO_H264 = os.path.join(CANVAS, 'hero-loop-h264.mp4')  # H.264 re-encode of the HEVC hero

# Export file -> (output file, clean URL). vercel.json has cleanUrls on.
PAGES = {
    'TBWI-Home.html': ('index.html', '/'),
    'TBWI-Aesthetics.html': ('aesthetics.html', '/aesthetics'),
    'TBWI-Medical-Wellness.html': ('medical-wellness.html', '/medical-wellness'),
    'TBWI-Longevity.html': ('longevity.html', '/longevity'),
    'TBWI-Privacy-Policy.html': ('privacy-policy.html', '/privacy-policy'),
    'TBWI-Medical-Disclaimer.html': ('medical-disclaimer.html', '/medical-disclaimer'),
    'TBWI-Thank-You.html': ('thank-you.html', '/thank-you'),
}

# Appointment requests used to go to the practice's Jotform; they now go to
# the survey in each page's "Start your wellness journey" section.
# Fullscript links are taken off the pages until the practice's dispensary
# link arrives.
JOTFORM_URL = 'https://form.jotform.com/251495476973069'
FULLSCRIPT_URL = 'https://fullscript.com/'

SURVEY_ID = 'bphxdsu2vMaIhYQsSrMC'
# LeadConnector survey embed. The survey draws its own card, so it sits
# straight on the section with no card of ours behind it. form_embed.js sizes
# the iframe to each step; the starting height is close to the first step's.
# The survey keeps about 60px of empty space under its card, so the call line
# below is pulled up into it.
SURVEY_HTML = (
    '      <div data-survey="" style="width:100%; max-width:680px; margin-top:28px">\n'
    '        <iframe src="https://api.leadconnectorhq.com/widget/survey/SURVEY_ID" id="SURVEY_ID" title="Start your wellness journey survey" '
    'scrolling="no" style="display:block; border:none; width:100%; height:370px; background:transparent"></iframe>\n'
    '      </div>\n'
    '      <p style="position:relative; margin:-34px 0 0; font-weight:300; font-size:0.95rem; color:rgba(247,244,237,0.78)">Prefer to talk? '
    'Call <a href="tel:9415547546" style="color:var(--gold-300); font-weight:500; text-decoration:none; white-space:nowrap">'
    '941-554-7546</a></p>\n'
).replace('SURVEY_ID', SURVEY_ID)

DESC_RE = re.compile(r'<meta name="description" content="([^"]*)">')


def fix(tpl, name):
    """Copy, link and display fixes applied to every page."""
    def sub(old, new, count=None):
        nonlocal tpl
        n = tpl.count(old)
        assert n and (count is None or n == count), (name, old[:60], n)
        tpl = tpl.replace(old, new)

    if name == 'TBWI-Thank-You.html':
        return fix_thank_you(tpl)

    # Links between pages and placeholder links.
    for src, (_, url) in PAGES.items():
        tpl = tpl.replace('href="%s#' % src, 'href="%s#' % url.rstrip('/') if url != '/' else 'href="/#')
        tpl = tpl.replace('href="%s"' % src, 'href="%s"' % url)
    # Appointment CTAs: every one goes to the "Start your wellness journey"
    # survey section, on this page when it has one, otherwise on the homepage.
    has_book = '<section id="book"' in tpl
    book = '#book' if has_book else '/#book'
    tpl, n = re.subn(r'href="https://form\.jotform\.com/(?:YOUR-FORM-ID|%s)" target="_blank" rel="noopener"'
                     % re.escape(JOTFORM_URL.rsplit('/', 1)[1]), 'href="%s"' % book, tpl)
    assert n >= 3 and 'jotform' not in tpl, (name, n)
    if has_book:
        # The section embeds the survey in place of its two buttons.
        tpl, n = re.subn(r'(<section id="book" [^>]*>.*?)\n      <div style="display:flex; justify-content:center; '
                         r'align-items:center; flex-wrap:wrap; gap:14px; margin-top:34px">.*?Start Your Wellness '
                         r'Journey</x-import>\n        </a>\n      </div>\n',
                         lambda m: m.group(1).replace(
                             'Submit a brief inquiry and a member of our team will personally reach out',
                             'Answer a few short questions and a member of our team will personally reach out')
                         + SURVEY_HTML, tpl, count=1, flags=re.S)
        assert n == 1, (name, 'survey')
        # A <script> inside the section is left inert when the page renders,
        # so the page script loads form_embed.js once the survey is on the page.
        sub('  componentDidMount() {\n    this.timers = [];\n',
            '  componentDidMount() {\n    this.timers = [];\n'
            "    if (!window.__tbwiSurveyEmbed) {\n"
            "      window.__tbwiSurveyEmbed = true;\n"
            "      setTimeout(() => { const s = document.createElement('script'); "
            "s.src = 'https://link.msgsndr.com/js/form_embed.js'; s.async = true; document.body.appendChild(s); }, 0);\n"
            "    }\n", 1)
        # Less room under the survey: the section's bottom padding drops from
        # 110px to 72px. The phone rules held the iframe at 440px and pushed
        # the last line down 28px; the survey sets its own height now.
        sub('max-width:820px; padding:110px 40px;', 'max-width:820px; padding:110px 40px 72px;', 1)
        tpl = tpl.replace('#book iframe { min-height: 440px !important; }', '#book iframe { min-height: 0 !important; }')
        tpl = tpl.replace('#book > div[data-reveal] > div:last-child { margin-top: 28px !important; }',
                          '#book > div[data-reveal] > [data-survey] { margin-top: 24px !important; }')
        tpl = tpl.replace('#book > div[data-reveal] { padding: 56px 20px !important; }',
                          '#book > div[data-reveal] { padding: 56px 20px 44px !important; }')
    # Footer legal links: older exports pointed them at the footer itself.
    tpl = re.sub(r'<a href="#contact"( style="[^"]*">Privacy Policy</a>)', r'<a href="/privacy-policy"\1', tpl)
    tpl = re.sub(r'<a href="#medical-disclaimer"( style="[^"]*">Medical Disclaimer</a>)', r'<a href="/medical-disclaimer"\1', tpl)
    assert re.search(r'href="/privacy-policy"[^>]*>Privacy Policy</a>', tpl) and \
        re.search(r'href="/medical-disclaimer"[^>]*>Medical Disclaimer</a>', tpl), name
    sub('https://us.fullscript.com/welcome/YOUR-DISPENSARY', FULLSCRIPT_URL)
    # Footer: the Fullscript link stays hidden until the practice's own
    # dispensary link arrives (the online shop is "coming soon").
    tpl, n = re.subn(r'\n[ \t]*<a href="%s"[^>]*>Fullscript Supplement Dispensary</a>' % re.escape(FULLSCRIPT_URL), '', tpl)
    assert n == 1, (name, 'fullscript', n)
    assert 'TBWI-' not in re.sub(r'<title>.*?</title>', '', tpl).replace('TBWI-logo', ''), name

    # Name style: "Dr." and "DO" together double up the title, so the
    # credentialed form is "Pamela Chapman, DO, DABOM".
    sub('Dr. Pamela Chapman, DO, DABOM', 'Pamela Chapman, DO, DABOM')
    if name == 'TBWI-Home.html':
        sub('>Dr. Pamela Chapman<', '>Pamela Chapman<', 1)  # credentials sit on the line below
    assert 'Dr. Pamela Chapman' not in re.sub(r'/\*.*?\*/', '', tpl, flags=re.S), name  # CSS comments aside

    # Header: no Contact link in the desktop menu or the phone menu. The
    # footer keeps its Contact column.
    tpl, n = re.subn(r'\n[ \t]*<a href="#contact"(?: data-mnav-link="")? style="[^"]*">Contact</a>', '', tpl)
    assert n == 2, (name, n)

    # Phones: the header appointment button is meant to hide (the menu has its
    # own), but the rule looked for href="#book" and the button now goes to the
    # form, so it stayed and pushed the menu button off screen.
    sub('[data-header-inner] > div:last-child > a[href="#book"] { display: none !important; }',
        '[data-header-inner] > div:last-child > a:last-child { display: none !important; }', 1)

    # Footer SRQ badge: no white tile. A single-colour render in the footer
    # link colour (#ECF0EE at the links' 0.72 opacity) sits straight on the
    # dark footer.
    badge = asset(os.path.join(ROOT, 'design', 'logos', 'srq-2026-footer.png'))
    tpl, n = re.subn(r'<span style="display:inline-flex; padding:7px 9px; border-radius:10px; background:#FFFFFF">'
                     r'<img src="[^"]*" alt="2026 SRQ Top Doctors, Peer Review" style="height:38px; width:auto; display:block"></span>',
                     '<img src="%s" alt="2026 SRQ Top Doctors, Peer Review" width="117" height="40" '
                     'style="height:40px; width:auto; display:block; flex-shrink:0; opacity:0.72">' % badge, tpl)
    assert n == 1, (name, 'badge', n)
    # Footer: no short disclaimer paragraph (the Medical Disclaimer page covers it).
    tpl, n = re.subn(r'\n[ \t]*<p id="medical-disclaimer"[^>]*><strong[^>]*>Medical disclaimer\.</strong>[^<]*</p>', '', tpl)
    assert n == 1, (name, 'disclaimer', n)

    # Internal review tags read as unfinished on a live page. The copy beside
    # them already says these options are only discussed at consultation; the
    # pending-review status is tracked in the PR and in this comment.
    if 'Pending regulatory review' in tpl:
        sub('>Pending regulatory review</span>',
            '><!-- PENDING REGULATORY REVIEW -->Consultation required</span>')

    # Map pin copy (shared page script; only the homepage shows the map).
    for key, (eb, title, desc) in PINS.items():
        tpl, n = re.subn(r"\b%s: \{ eb: '[^']*', title: '[^']*', desc: '[^']*' \}" % key,
                         "%s: { eb: '%s', title: '%s', desc: '%s' }" % (key, eb, title, desc), tpl)
        assert n == 1, (name, key)

    if name != 'TBWI-Home.html':
        # Phones: the shared "#top { min-height: 100svh }" is for the homepage
        # hero. On the inner pages it stretched the hero to a full screen, so
        # the breadcrumb sat mid-screen with empty space or photo under it.
        sub('      #top[data-screen-label="Hero"] { border-radius: 0 0 22px 22px !important; }\n',
            '      #top[data-screen-label="Hero"] { border-radius: 0 0 22px 22px !important; }\n'
            '      #top { min-height: 0 !important; }\n', 1)

    if name == 'TBWI-Aesthetics.html':
        # Not every option is "placed" (laser, hair restoration), and who
        # performs each treatment varies; the physician designs the plan.
        sub('Each option is selected and placed by a physician, with results that look like you.',
            'Every treatment plan is designed by a physician, with results that look like you.', 1)

    if name == 'TBWI-Longevity.html':
        # Patient Resources: no Fullscript. The practice is building its own
        # shop, so the button goes to the contact details in the footer and
        # the card that named Fullscript announces the online shop instead.
        sub('Explore professional-grade nutritional supplements through our Fullscript dispensary. ',
            'Explore professional-grade nutritional supplements. ', 1)
        sub('          <div style="margin-top:28px">\n'
            '            <a href="%s" target="_blank" rel="noopener" style="text-decoration:none">\n'
            '              <x-import component-from-global-scope="TBWIDesignSystem_4a5da9.Button" variant="gold" size="md" hint-size="auto,44px">Shop Professional-Grade Supplements</x-import>\n'
            '            </a>\n'
            '          </div>\n' % FULLSCRIPT_URL,
            '          <div style="margin-top:28px">\n'
            '            <a href="#contact" style="text-decoration:none">\n'
            '              <x-import component-from-global-scope="TBWIDesignSystem_4a5da9.Button" variant="gold" size="md" hint-size="auto,44px">Contact Us</x-import>\n'
            '            </a>\n'
            '          </div>\n', 1)
        sub('<span style="font-family:var(--font-display); font-weight:600; font-size:2rem; line-height:1; color:var(--ink-900)">Fullscript</span>',
            '<span style="font-family:var(--font-display); font-weight:600; font-size:clamp(2.1rem,3vw,2.6rem); line-height:1.02; '
            'color:var(--ink-900)">Online Shop <em style="display:block; font-weight:500; color:var(--teal-700)">Coming Soon</em></span>', 1)
        sub('<i data-lucide="pill" style="width:19px; height:19px"></i>',
            '<i data-lucide="shopping-bag" style="width:19px; height:19px"></i>', 1)
        sub('<div style="display:flex; align-items:center; justify-content:space-between; gap:12px">\n'
            '            <span style="font-family:var(--font-display)',
            '<div style="display:flex; align-items:flex-start; justify-content:space-between; gap:12px">\n'
            '            <span style="font-family:var(--font-display)', 1)
        sub('>Supplement Dispensary for TBWI patients</p>',
            '>Our own supplement shop for TBWI patients is on the way. Until it opens, contact us and we\'ll help you get what you need.</p>', 1)
        sub('<p style="margin:10px 0 0; font-weight:400; font-size:0.92rem; line-height:1.55; color:var(--ink-700)">Our own',
            '<p style="margin:14px 0 0; font-weight:400; font-size:0.92rem; line-height:1.55; color:var(--ink-700)">Our own', 1)
        assert 'fullscript' not in tpl.lower(), name

    if name == 'TBWI-Home.html':
        # Pins respond to tap as well as hover.
        sub('Hover a pin to see', 'Hover or tap a pin to see', 2)
        # Mobile map: a !important height pinned the 3D plane at 420px inside a
        # 250px box, so the flat map rose over the clinic text while scrolling in.
        sub('      [data-area-plane] { height: 420px !important; }\n', '', 1)
        # Mobile process: the scale meant for decorative rings also shrank the
        # photo shade, leaving a grey box under the step counter.
        sub('      [data-rs="proc"] [data-media] > div:last-child { transform: scale(0.7); }\n', '', 1)
        # Map pins name only PMC service areas. The design's Palma Sola pin
        # sits on the Cortez peninsula, so it becomes Cortez; the Northwest
        # Bradenton pin, on the Manatee River, becomes Bradenton.
        sub('aria-label="Palma Sola"', 'aria-label="Cortez"', 1)
        sub('<span data-full="">Palma Sola</span><span data-short="" style="display:none">Palma Sola</span>',
            '<span data-full="">Cortez</span><span data-short="" style="display:none">Cortez</span>', 1)
        sub('aria-label="Northwest Bradenton"', 'aria-label="Bradenton"', 1)
        sub('<span data-full="">Northwest Bradenton</span><span data-short="" style="display:none">NW Bradenton</span>',
            '<span data-full="">Bradenton</span><span data-short="" style="display:none">Bradenton</span>', 1)
        sub('alt="Map of Northwest Bradenton, Palma Sola, Anna Maria Island, and Longboat Key"',
            'alt="Map of Bradenton, Anna Maria Island, Cortez, and Longboat Key"', 1)
        # Phones: the island labels piled onto each other and the clinic label.
        # Only the clinic and the tapped pin show a name; the rest show the pin.
        sub('      [data-area-map] { height: 250px !important; }\n',
            '      [data-area-map] { height: 250px !important; }\n'
            '      [data-area-pin]:not(.is-on):not([data-area-key="clinic"]) [data-pin-name] { display: none !important; }\n', 1)
        # About photo: no Top Doctor badge on the portrait (it stays in the footer).
        tpl, n = re.subn(r'\n[ \t]*<span data-fig-badge="".*?</span>(?=\n)', '', tpl, count=1, flags=re.S)
        assert n == 1, name
        # "More than a medspa" marquee: affiliation and recognition logos in
        # place of the service tiles.
        tpl, n = re.subn(r'(<div data-marquee="" style="[^"]*">).*?(\n      </div>\n    </div>)',
                         lambda m: m.group(1) + logo_marquee() + m.group(2), tpl, count=1, flags=re.S)
        assert n == 1, name
        # The logo loop is longer than the old tile loop; 56s keeps it at about
        # the old pace (~55px/s) instead of rushing.
        sub('animation:tbwiMarqueeL 32s linear infinite', 'animation:tbwiMarqueeL 56s linear infinite', 1)
        sub('(this.props.marqueeSpeed ?? 32)', '(this.props.marqueeSpeed ?? 56)', 1)
        sub('&quot;default&quot;: 32, &quot;tsType&quot;: &quot;number&quot;, &quot;section&quot;: &quot;Motion&quot;',
            '&quot;default&quot;: 56, &quot;tsType&quot;: &quot;number&quot;, &quot;section&quot;: &quot;Motion&quot;', 1)
        sub('      [data-marq-wrap] { margin-top: 44px !important; }\n',
            '      [data-marq-wrap] { margin-top: 44px !important; --logo-scale: 0.72; }\n', 1)

        # "What to Expect" photos: alt text that says what each photo shows
        # (they were empty). The photos don't match their step titles one to
        # one, so the text follows the picture, not the step.
        a = tpl.index('<section id="process"')
        b = tpl.index('</section>', a)
        part = tpl[a:b]
        for uuid, alt in [
            ('99df870f-31ec-46e4-9df8-9f710e977866', 'One-on-one consultation with Pamela Chapman, DO, DABOM'),
            ('cef16250-e8bb-498c-be9f-c38e5ed1e203', 'TBWI team member taking notes beside lab samples'),
            ('191661ed-679f-4809-9d12-ef0b5a6f444b', 'Personalized wellness plan reviewed with a patient at TBWI'),
            ('394537cf-ce1d-448f-a691-5f3408460642', 'Provider preparing a patient for an aesthetic treatment at TBWI'),
        ]:
            old = 'src="%s" alt=""' % uuid
            assert part.count(old) == 1, (name, uuid)
            part = part.replace(old, 'src="%s" alt="%s"' % (uuid, alt))
        assert 'alt=""' not in part, name
        tpl = tpl[:a] + part + tpl[b:]

        # Hero, desktop only: a soft dark shade behind the headline block so
        # the text reads over bright frames of the video. It sits inside the
        # copy's stacking context (under the text, over the video) and fades
        # out at the edges, so the rest of the image keeps its brightness.
        sub('    #top[data-loading] [data-hero-copy] *,',
            '    @media (min-width: 769px) {\n'
            '      [data-hero-copy]::before { content: ""; position: absolute; z-index: -1; pointer-events: none; '
            'left: 50%; top: calc(47vh - 110px); bottom: -90px; width: min(1300px, 100vw); transform: translateX(-50%); '
            'background: radial-gradient(ellipse 50% 50% at 50% 50%, rgba(20,27,23,0.50) 0%, rgba(20,27,23,0.34) 40%, '
            'rgba(20,27,23,0.12) 70%, rgba(20,27,23,0) 100%); }\n'
            '    }\n'
            '    #top[data-loading] [data-hero-copy] *,', 1)

    if name == 'TBWI-Home.html':
        # Reviews: the four real patient reviews in place of the design's
        # placeholder testimonials. Wording is verbatim apart from one typo
        # ("Chapamn"). No reviewer location or treatment is claimed beyond
        # what the review itself says.
        sub('Kind words from patients in Northwest Bradenton, Anna Maria Island, and beyond. Individual results vary.',
            'Kind words from our patients. Individual results vary.', 1)
        for (old_ini, old_name, old_label, old_title, old_quote), (ini, who, title, quote) in zip(OLD_REVIEWS, REVIEWS):
            sub('>%s</span>' % old_ini, '>%s</span>' % ini, 1)
            sub('>%s</span>' % old_name, '>%s</span>' % who, 1)
            sub('>%s</span>' % old_label, '>TBWI patient</span>', 1)
            sub('>%s</div>' % old_title, '>%s</div>' % e(title), 1)
            sub('>%s</p>' % old_quote, '>“%s”</p>' % e(quote), 1)
        # These reviews run longer than the placeholders; slightly smaller
        # type keeps the fanned cards compact.
        a, b = tpl.index('<section id="reviews"'), tpl.index('</section>', tpl.index('<section id="reviews"'))
        part = tpl[a:b]
        assert part.count('font-size:1.35rem; line-height:1.2') == 4 and part.count('font-size:0.9rem; line-height:1.6') == 4, name
        part = part.replace('font-size:1.35rem; line-height:1.2', 'font-size:1.12rem; line-height:1.25')
        part = part.replace('font-size:0.9rem; line-height:1.6', 'font-size:0.84rem; line-height:1.55')
        tpl = tpl[:a] + part + tpl[b:]
        # Fan spacing: full-length reviews were hidden where the cards
        # overlapped, so the fan opens wider (no overlap on desktop) and tilts
        # less. The script still narrows it on smaller screens.
        for old, new in [('data-rot="-11" data-x="-390" data-y="34"', 'data-rot="-6" data-x="-486" data-y="22"'),
                         ('data-rot="-4" data-x="-130" data-y="6"', 'data-rot="-2" data-x="-162" data-y="4"'),
                         ('data-rot="4" data-x="130" data-y="6"', 'data-rot="2" data-x="162" data-y="4"'),
                         ('data-rot="11" data-x="390" data-y="34"', 'data-rot="6" data-x="486" data-y="22"')]:
            sub(old, new, 1)
        # Narrow the fan so the outer cards (half width 150px, plus tilt) stay
        # on screen: the outer card's offset is scaled to fit the viewport.
        sub('const k = Math.max(0.42, Math.min(1, (w - 300) / 780));',
            'const k = Math.max(0.42, Math.min(1, (window.innerWidth / 2 - 180) / 486));', 1)

    # Footer: the About link is named for the section it opens.
    foot = tpl.index('<footer')
    tail, n = re.subn(r'>Meet Pamela Chapman, DO, DABOM</a>', '>About &amp; Our Philosophy</a>', tpl[foot:])
    assert n == 1, (name, n)
    # Footer "Communities Served": the PMC's service areas, by county.
    m = re.search(r'(>Communities Served</div>\s*)<div style="display:flex; flex-direction:column; gap:13px">'
                  r'\s*<a href="([^"]*#areas)" (style="[^"]*" style-hover="[^"]*")>.*?</div>', tail, re.S)
    assert m, name
    groups = ''.join(
        '\n          <div>\n            <a href="%s" %s>%s</a>\n'
        '            <p style="margin:6px 0 0; max-width:250px; font-weight:300; font-size:0.82rem; line-height:1.6; '
        'color:rgba(236,240,238,0.55)">%s</p>\n          </div>' % (m.group(2), m.group(3), county, ', '.join(places))
        for county, places in SERVICE_AREAS)
    tail = (tail[:m.start()] + m.group(1) + '<div style="display:flex; flex-direction:column; gap:18px">'
            + groups + '\n        </div>' + tail[m.end():])
    tpl = tpl[:foot] + tail

    if name == 'TBWI-Home.html':
        # Service areas section, FAQ and reviews heading follow the PMC's
        # two-county list instead of Northwest Bradenton and the islands.
        sub('>Serving Northwest Bradenton and Anna Maria Island</h2>', '>Serving Manatee and Sarasota Counties</h2>', 1)
        intro = re.search(r'(<p data-sec-intro="" style="margin:14px 0 0; max-width:540px;[^"]*">)'
                          r'Our practice on Manatee Avenue West is minutes from Palma Sola[^<]*</p>', tpl)
        assert intro, name
        tpl = tpl.replace(intro.group(0), intro.group(1) + (
            'Our practice on Manatee Avenue West in Bradenton welcomes patients from across both counties.</p>'
            '\n        <div data-area-list="" style="display:flex; flex-wrap:wrap; justify-content:center; gap:10px 40px; '
            'max-width:760px; margin:20px auto 0">%s\n        </div>' % ''.join(
                '\n          <p style="margin:0; max-width:420px; font-weight:300; font-size:0.92rem; line-height:1.6; '
                'color:rgba(236,240,238,0.62)"><span style="display:block; font-weight:500; font-size:11.5px; '
                'letter-spacing:0.22em; text-transform:uppercase; color:var(--sage-300); margin-bottom:4px">%s</span>%s</p>'
                % (county, ', '.join(places)) for county, places in SERVICE_AREAS)), 1)
        sub('Our practice is at 6114 Manatee Ave W in Northwest Bradenton, close to Palma Sola, Perico Island, '
            'Anna Maria, Holmes Beach, and Bradenton Beach. We also welcome patients from Cortez, Longboat Key, '
            'and across Manatee County.',
            'Our practice is at 6114 Manatee Ave W in Bradenton. We serve patients across Manatee County (%s) '
            'and Sarasota County (%s).' % (series(SERVICE_AREAS[0][1]), series(SERVICE_AREAS[1][1])), 1)
        sub('<em>across Bradenton and the islands</em>', '<em>across Manatee and Sarasota counties</em>', 1)
        for gone in ('Palma Sola', 'Perico', 'Greater Bradenton', 'Northwest Bradenton and'):
            assert gone not in tpl, (name, gone)
        # "Med spa" is the PMC's spelling and how patients search.
        sub('>More than a medspa<', '>More than a med spa<', 1)
        sub('<span data-rw="">medspa.</span>', '<span data-rw="">med </span><span data-rw="">spa.</span>', 1)
        sub('How is TBWI different from a medspa?', 'How is TBWI different from a med spa?', 1)
        assert 'medspa' not in tpl, name
    return tpl


HOME_URL = 'https://thebeautyandwellnessinstitute.vercel.app/'


def fix_thank_you(tpl):
    """The survey's confirmation page: no header or footer, so only its own fixes."""
    def sub(old, new, count):
        nonlocal tpl
        assert tpl.count(old) == count, ('thank-you', old[:60], tpl.count(old))
        tpl = tpl.replace(old, new)

    # The logo and the "Back to home" button go to the live homepage.
    sub('href="TBWI-Home.html"', 'href="%s"' % HOME_URL, 2)
    assert 'TBWI-' not in re.sub(r'<title>.*?</title>', '', tpl), 'thank-you links'
    # head() needs a description; the page stays out of search (noindex).
    sub('<meta name="robots" content="noindex">',
        '<meta name="robots" content="noindex">\n  <meta name="description" content="Thank you for contacting The Beauty '
        'and Wellness Institute. A member of our care team will reach out within one business day.">', 1)
    # Name style, as on the other pages.
    sub('alt="The Beauty and Wellness Institute, Dr. Pamela Chapman"', 'alt="The Beauty and Wellness Institute"', 1)
    sub('next steps with Dr. Pamela Chapman.', 'next steps with Pamela Chapman, DO, DABOM.', 1)
    assert 'Dr. Pamela Chapman' not in re.sub(r'/\*.*?\*/', '', tpl, flags=re.S), 'thank-you name'

    # Layout. Phones: the 56px top and bottom padding and the gaps are trimmed
    # so the whole message fits on one screen, and the two buttons stack at
    # full width instead of wrapping unevenly. Short screens (small phones,
    # landscape) get a smaller logo, badge and gaps; short landscape screens
    # start at the top so the logo never sits under the browser bar.
    sub('  </style>\n</helmet>',
        '    @media (max-width: 560px) {\n'
        '      main[data-screen-label="Thank You"] { padding: 40px 20px !important; }\n'
        '      main[data-screen-label="Thank You"] h1 { margin-top: 22px !important; }\n'
        '      main[data-screen-label="Thank You"] p { font-size: 1rem !important; }\n'
        '      [data-ty-actions] { flex-direction: column; align-items: stretch; width: 100%; max-width: 340px; margin-top: 28px !important; }\n'
        '      [data-ty-actions] > a { justify-content: center; }\n'
        '    }\n'
        '    @media (max-height: 700px) {\n'
        '      main[data-screen-label="Thank You"] > a img { height: 72px !important; }\n'
        '      main[data-screen-label="Thank You"] > div { margin-top: 26px !important; }\n'
        '      main[data-screen-label="Thank You"] > div > span:first-child { width: 60px !important; height: 60px !important; }\n'
        '      main[data-screen-label="Thank You"] h1 { margin-top: 18px !important; }\n'
        '      main[data-screen-label="Thank You"] p { margin-top: 12px !important; line-height: 1.6 !important; }\n'
        '      [data-ty-actions] { margin-top: 22px !important; }\n'
        '    }\n'
        '    @media (max-height: 560px) and (orientation: landscape) {\n'
        '      main[data-screen-label="Thank You"] { justify-content: flex-start !important; padding-top: 28px !important; padding-bottom: 28px !important; }\n'
        '    }\n'
        '    @media (prefers-reduced-motion: reduce) {\n'
        '      main[data-screen-label="Thank You"] *, main[data-screen-label="Thank You"] { animation: none !important; }\n'
        '      main[data-screen-label="Thank You"] path { stroke-dashoffset: 0 !important; }\n'
        '    }\n'
        '  </style>\n</helmet>', 1)
    sub('<div style="display:flex; flex-wrap:wrap; justify-content:center; gap:12px; margin-top:32px;',
        '<div data-ty-actions="" style="display:flex; flex-wrap:wrap; justify-content:center; gap:12px; margin-top:32px;', 1)
    return tpl


# Primary service areas, exactly as listed in the PMC (Longboat Key spans
# both counties).
SERVICE_AREAS = [
    ('Manatee County', ['Anna Maria', 'Bradenton', 'Bradenton Beach', 'Cortez', 'Ellenton', 'Holmes Beach',
                        'Lakewood Ranch', 'Longboat Key', 'Myakka City', 'Palmetto', 'Parrish']),
    ('Sarasota County', ['Sarasota', 'Venice', 'North Port', 'Longboat Key']),
]

# Homepage map pins: (eyebrow, title, description) by pin key.
PINS = {
    'ami': ('Manatee County', 'Anna Maria', 'At the north end of Anna Maria Island, a short drive over the Manatee Avenue bridge.'),
    'holmes': ('Manatee County', 'Holmes Beach', 'On Anna Maria Island, minutes from the clinic across the Manatee Avenue bridge.'),
    'bbeach': ('Manatee County', 'Bradenton Beach', 'At the south end of Anna Maria Island, an easy drive up to Manatee Avenue West.'),
    'palma': ('Manatee County', 'Cortez', 'The historic fishing village by the Cortez Bridge, a short drive from the clinic.'),
    'nwb': ('Manatee County', 'Bradenton', 'Home to our practice on Manatee Avenue West.'),
    'lbk': ('Manatee & Sarasota Counties', 'Longboat Key', 'A scenic drive north along Gulf of Mexico Drive.'),
}


def series(xs):
    return ', '.join(xs[:-1]) + ', and ' + xs[-1]


from html import escape as e

# Homepage reviews: (initial, name, headline, quote), from the practice's
# published patient reviews.
REVIEWS = [
    ('J', 'Julia', 'Dr. Chapman really takes the time to listen.',
     'Dr. Chapman really takes the time to listen to you and I feel that she really hears what my concerns are. '
     'She offers natural solutions for weight loss and regulating hormones (as well as other issues). I love the '
     'idea that I can feel in control of my health and wellness. I highly recommend Dr. Chapman.'),
    ('D', 'Deardra', 'One of the best doctors that I have seen.',
     'Dr. Chapman is one of the best doctors that I have seen since moving to Florida in 2014. She is patient, '
     'well informed and listens to her patients and their concerns. I have recommended her to several friends.'),
    ('J', 'Jennifer', 'Dr. Chapman has been great.',
     'I’ve gone to her for injectables, advice, and functional medicine. The functional medicine is very thorough. '
     'It takes a while to get going, but once the process starts she really gives her full attention and seems '
     'like she actually cares about trying to “fix” you.'),
    ('A', 'Ashley', 'Highly recommend Dr. Chapman!',
     'She is very comforting & friendly and takes the time to listen to your needs and present recommendations. '
     'I had never received a Botox treatment and she was very conservative with her approach, which I appreciated. '
     'I have been very pleased with the results!'),
]
# The design export's placeholder cards, in fan order.
OLD_REVIEWS = [
    ('SM', 'Sarah M.', 'Aesthetics patient, Anna Maria Island', 'Natural, and finally me.',
     '“She took time to understand the whole picture. My results look natural, and I feel like myself again.”'),
    ('RT', 'Rebecca T.', 'Medical weight management patient', 'Energy I forgot I had.',
     '“The program changed my energy, my sleep, my skin. I only wish I had started sooner.”'),
    ('DK', 'Daniel K.', 'Hormone therapy patient', 'Care that actually listens.',
     '“Every visit feels unhurried. The labs explained things no one else had, and the plan finally made sense.”'),
    ('LP', 'Lauren P.', 'IV wellness patient, Holmes Beach', 'An hour that resets the week.',
     '“Calm, beautiful, and never rushed. The IV lounge has become my favorite reset.”'),
]


# Logos for the homepage marquee, in design/logos/: single-colour renders in
# the section's heading colour (#E7EBDF) with transparent backgrounds, made
# from the supplied artwork without stretching. Heights follow equal visual
# area (height = sqrt(AREA / aspect)), capped so the square badge doesn't tower.
LOGOS = [
    ('aafp.png', 'American Academy of Family Physicians'),
    ('acofp.png', 'American College of Osteopathic Family Physicians'),
    ('ifm.png', 'The Institute for Functional Medicine'),
    ('srq-2026.png', 'Peer-Selected 2026 SRQ Top Doctor, Family Medicine'),
    ('srq-2020.png', 'SRQ Magazine Top Doctors Peer Review 2020 Honoree'),
]
LOGO_AREA, LOGO_MAX_H = 6400, 70


def asset(path):
    b = open(path, 'rb').read()
    name = '%s%s' % (hashlib.sha256(b).hexdigest()[:16], os.path.splitext(path)[1])
    open(os.path.join(ROOT, 'assets', 'site', name), 'wb').write(b)
    return '/assets/site/' + name


def logo_marquee():
    from PIL import Image
    items = []
    for f, alt in LOGOS:
        path = os.path.join(ROOT, 'design', 'logos', f)
        w, h = Image.open(path).size
        height = min(LOGO_MAX_H, round((LOGO_AREA * h / w) ** 0.5))
        items.append((asset(path), alt, height, round(height * w / h)))

    def logo(src, alt, height, width, hidden):
        return ('<img src="%s" alt="%s" width="%d" height="%d" loading="eager" decoding="async" '
                'style="height:calc(%dpx * var(--logo-scale, 1)); width:auto; flex-shrink:0; display:block; opacity:0.92"%s>'
                ) % (src, '' if hidden else alt, width, height, height, ' aria-hidden="true"' if hidden else '')

    # Each half of the loop repeats the five logos three times, so a half is
    # wider than any screen and the -50% loop never shows a gap.
    def half(hidden):
        return ('\n        <div data-logo-set="" style="display:flex; align-items:center; gap:76px; padding-right:76px">%s\n        </div>'
                % ''.join('\n          ' + logo(*it, hidden=hidden or r > 0) for r in range(3) for it in items))
    return half(False) + half(True)


def head(tpl, url):
    """Favicon, theme color, canonical and Open Graph tags from the page's own title and description."""
    title = re.search(r'<title>(.*?)</title>', tpl, re.S).group(1).strip()
    desc = DESC_RE.search(tpl).group(1)
    tags = ('<meta name="theme-color" content="#26302D">\n<link rel="icon" href="/favicon.svg" type="image/svg+xml">\n'
            '<link rel="canonical" href="https://thebeautyandwellnessinstitute.com%s">\n'
            '<meta property="og:type" content="website">\n<meta property="og:title" content="%s">\n'
            '<meta property="og:description" content="%s">\n') % (url, title, desc)
    return tags, title, desc


def build(src, out, url):
    t = open(os.path.join(CANVAS, src), encoding='utf-8').read()

    def grab(kind):
        m = re.search(r'(<script type="__bundler/%s">\s*)(.*?)(\s*</script>)' % kind, t, re.S)
        return m, json.loads(m.group(2))

    m_man, man = grab('manifest')
    m_tpl, tpl = grab('template')
    tpl = fix(tpl, src)
    tags, title, desc = head(tpl, url)
    tpl = tpl.replace('</title>\n', '</title>\n' + tags, 1) if '</title>\n' in tpl else tpl.replace('</title>', '</title>\n' + tags, 1)

    outdir = os.path.join(ROOT, 'assets', 'site')
    os.makedirs(outdir, exist_ok=True)
    ext = {'image/jpeg': 'jpg', 'image/png': 'png', 'video/mp4': 'mp4'}
    for uuid in list(man):
        e = man[uuid]
        if e['mime'] not in ext:
            continue
        b = base64.b64decode(e['data'])
        if e['compressed']:
            b = gzip.decompress(b)
        if e['mime'] == 'video/mp4':
            b = open(HERO_H264, 'rb').read()
        name = '%s.%s' % (hashlib.sha256(b).hexdigest()[:16], ext[e['mime']])
        if uuid in tpl:  # media the fixes removed (the footer badge) is dropped
            open(os.path.join(outdir, name), 'wb').write(b)
            tpl = tpl.replace(uuid, '/assets/site/' + name)
        del man[uuid]

    def enc(o):
        return json.dumps(o, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\u002F')

    html = t[:m_man.start(2)] + enc(man) + t[m_man.end(2):m_tpl.start(2)] + enc(tpl) + t[m_tpl.end(2):]
    # The loader page shown before the bundle unpacks gets the same head tags.
    loader_title = re.search(r'<title>.*?</title>', html[:m_man.start(2)], re.S).group(0)
    html = html.replace(loader_title, '%s\n  <meta name="description" content="%s">\n  %s' % (
        loader_title, desc, tags.rstrip('\n').replace('\n', '\n  ')), 1)
    open(os.path.join(ROOT, out), 'w', encoding='utf-8').write(html)
    print(out, len(html.encode()), 'bytes; manifest entries left', len(man))


# The shop: a preview page, not linked from the rest of the site and kept out
# of search until it launches. This export renders directly (no bundler
# manifest), so its images are pulled out of the data: URIs instead.
STORE = ('TBWI-Store.html', 'store.html', '/store')
IMG_URI_RE = re.compile(r'data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)')


def build_store(src, out, url):
    t = open(os.path.join(CANVAS, src), encoding='utf-8').read()

    def sub(old, new, count):
        nonlocal t
        assert t.count(old) == count, ('store', old[:60], t.count(old))
        t = t.replace(old, new)

    # Links: other pages by clean URL; appointment links go to the
    # homepage's "Start your wellness journey" survey.
    sub('href="TBWI-Home.html#treatments"', 'href="/#treatments"', 1)
    sub('href="TBWI-Home.html"', 'href="/"', 2)
    sub('href="TBWI-Privacy-Policy.html"', 'href="/privacy-policy"', 1)
    sub('href="TBWI-Medical-Disclaimer.html"', 'href="/medical-disclaimer"', 1)
    sub('href="%s" target="_blank" rel="noopener"' % JOTFORM_URL, 'href="/#book"', 2)
    assert 'TBWI-' not in re.sub(r'<title>.*?</title>', '', t).replace('TBWI-logo', ''), 'store links'
    # Name style, as on the other pages.
    sub('curated by Dr. Pamela Chapman, DO, DABOM,', 'curated by Pamela Chapman, DO, DABOM,', 1)
    sub('selected by Dr. Pamela Chapman, DO, DABOM,', 'selected by Pamela Chapman, DO, DABOM,', 1)
    sub('alt="Dr. Pamela Chapman"', 'alt="Pamela Chapman, DO, DABOM"', 1)
    # Preview only: out of search, with the usual head tags.
    desc = DESC_RE.search(t).group(1)
    tags, _, _ = head('<title>%s</title>' % re.search(r'<title>(.*?)</title>', t, re.S).group(1)
                      + '<meta name="description" content="%s">' % desc, url)
    sub('<meta name="description" content="%s">' % desc,
        '<meta name="robots" content="noindex, nofollow">\n  <meta name="description" content="%s">\n  %s'
        % (desc, tags.rstrip('\n').replace('\n', '\n  ')), 1)

    outdir = os.path.join(ROOT, 'assets', 'site')
    os.makedirs(outdir, exist_ok=True)

    def img(m):
        b = base64.b64decode(m.group(2))
        name = '%s.%s' % (hashlib.sha256(b).hexdigest()[:16], 'jpg' if m.group(1) == 'jpeg' else m.group(1))
        open(os.path.join(outdir, name), 'wb').write(b)
        return '/assets/site/' + name
    t, n = IMG_URI_RE.subn(img, t)
    open(os.path.join(ROOT, out), 'w', encoding='utf-8').write(t)
    print(out, len(t.encode()), 'bytes;', n, 'images moved to assets/site')


if __name__ == '__main__':
    for src, (out, url) in PAGES.items():
        build(src, out, url)
    build_store(*STORE)
