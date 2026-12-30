"""Turns a spoken sentence into (action, argument). Pure text, no side effects."""
import re
import unicodedata


def norm(text):
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[;,!?«»\"]", " ", text)).strip(" .")


ARTICLE = r"(?:(?:το|τη|την|τον|τα|τους|ενα|μια|μου) )*"
OPEN = r"(?:ανοιξε|ανοιξτε|ανοιξει|ανοιγε|open)"
FIND = r"(?:βρες|βρεις|ψαξε|ψαξτε|search|find)"
REPO = r"(?:repo|ρεπο|ριπο|ρεπό|project|προτζεκτ|εργο)"
RULES = [
    ("techmate", r"(?:φτιαξε|δημιουργησε|βαλε|κλεισε|γραψε|κρατα|προσθεσε|κανε) .*(?:ραντεβου|υπενθυμιση|υπενθυμηση|σημειωση|εργασια).*"),
    ("techmate", r"(?:βρες|βρεις|ανοιξε|δειξε) (?:μου )?" + ARTICLE + r"(?:πελατη|πελατισσα|σημειωση|σημειωσεις|ραντεβου)(?: .*)?"),
    ("shutdown", r"(?:κλεισε|σβησε) " + ARTICLE + r"(?:υπολογιστη|pc|πισι)"),
    ("restart", r"(?:κανε )?επανεκκινηση(?: .*)?"),
    ("volume_up", r"(?:ανεβασε|δυναμωσε) .*(?:ηχο|ενταση|φωνη)"),
    ("volume_down", r"(?:κατεβασε|χαμηλωσε) .*(?:ηχο|ενταση|φωνη)"),
    ("mute", r"(?:σιγαση|κλεισε τον ηχο|mute)"),
    ("claude", r"(?:πες στο|πες στον|ρωτα το|ρωτα τον) (?:claude|κλοντ|κλωντ)(?: code| κοουντ)? (?:να )?(.+)"),
    ("codex", r"(?:πες στο|πες στον|ρωτα το|ρωτα τον) (?:codex|κοντεξ|chatgpt|τσατ ?τζιπιτι) (?:να )?(.+)"),
    ("opencode", r"(?:πες στο|πες στον|ρωτα το|ρωτα τον) (?:open ?code|οπεν ?κοουντ|οπεν ?κοντ) (?:να )?(.+)"),
    ("agy", r"(?:πες στο|πες στον|ρωτα το|ρωτα τον) (?:antigravity|anti gravity|αντιγκραβιτι|αντι γκραβιτι) (?:να )?(.+)"),
    ("gh_clone", r"(?:κατεβασε|φερε) (?:μου )?" + ARTICLE + REPO + r" (.+)"),
    ("gh_new", r"(?:φτιαξε|δημιουργησε) (?:μου )?" + ARTICLE + r"(?:νεο |καινουργιο )?(?:repo|ρεπο|ριπο) (.+)"),
    ("gh_push", r"ανεβασε (?:μου )?(?:τις )?αλλαγες(?: (?:στο|του) (?:" + REPO + r" )?(.+))?"),
    ("gh_push", r"ανεβασε " + ARTICLE + REPO + r"(?: (.+))?"),
    ("gh_changes", r"τι (?:αλλαξε|εχει αλλαξει|αλλαγες εχει)(?: (?:στο|στον|στη) (?:" + REPO + r" )?(.+))?"),
    ("make", r"(?:φτιαξε|δημιουργησε) (?:μου )?(.+)"),
    ("play", r"(?:πατα|παιξε|κανε) (?:το )?(?:play|πλει)(?: (?:στο|στον|στη|το) (.+))?"),
    ("tabs", OPEN + r" (\d+) (?:σελιδες|καρτελες|tabs)(?: .*)?"),
    ("file", FIND + r" " + ARTICLE + r"(?:αρχειο|φακελο) (.+)"),
    ("product", FIND + r" " + ARTICLE + r"(?:κωδικο(?: προιοντος)?|προιον|καμερα) (.+)"),
    ("search", FIND + r" " + ARTICLE + r"(.+?) (?:στο|στον) (?:chrome|google|χρομ|γκουγκλ|ιντερνετ)"),
    ("search", r"(?:γκουγκλαρε|googlare) (.+)"),
    ("open", OPEN + r" " + ARTICLE + r"(.+)"),
]


def parse(text):
    clean = norm(text)
    for action, pattern in RULES:
        m = re.fullmatch(pattern, clean)
        if m:
            if action == "techmate":  # the whole sentence goes to the TechMate AI
                return "ask", text.strip()
            arg = next((g for g in m.groups() if g), "")
            if action == "product" and re.search(FIND + r" .*καμερα", clean):
                arg = "κάμερα " + arg
            return action, arg
    return "ask", text.strip()


def strip_wake(text, names):
    """Returns the command after the wake name, or None when the name was not said."""
    clean = norm(text)
    for name in names:
        n = norm(name)
        if n and (clean == n or clean.startswith(n + " ")):
            return clean[len(n):].strip()
    return None
