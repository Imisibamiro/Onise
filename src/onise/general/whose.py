"""Whose visas an ad talks about: those of the person it hires, or those of the people that person will look after.

An immigration adviser, a clerk in a residence office or a student adviser works with visas all day. Their ads are full of the
words an offer uses, and offer nothing. An ad that also says plainly that the employer sponsors still counts: many such firms do."""
import re

ANY = re.I
_VISA = r"(?:\bvisas?\b|\bvisum\w*|\bimmigration\b|\b(?:work|residence) permits?\b|\baufenthalt\w*|\barbeitserlaubnis\w*|\barbetstillstånd|\buppehållstillstånd|\barbejdstilladelse|\bopholdstilladelse)"
_THEM = (r"(?:clients?|customers?|students?|scholars|participants?|pupils?|travell?ers?|tourists?|kund(?:en|innen)\w*|mandant\w*|klient\w*|\w*teilnehm\w*|studierend\w*|"
         r"student(?:en|innen)\w*|schüler\w*|reisende\w*|antragsteller\w*|klanten|deelnemers|kunder|studerende)\b")

# the employer sponsors the person it hires, said so plainly that nothing else in the ad matters
PLAIN = re.compile(r"\b(we|(the|our) (company|firm|bank|university|school|college))\b[^.\n]{0,30}\bsponsor(s|ing)?\b"
                   r"|\b(we|(the|our) (company|firm|bank|university|school|college))\b[^.\n]{0,30}\b(offers?|provides?)\b[^.\n]{0,25}\bsponsorship\b"
                   r"|\bsponsorship\W{0,4}((is|are|can be|may be|will be) )?(also )?(available|offered|provided|possible|yes|considered|supported|where|for (eligible|exceptional|successful|qualified|suitable|this|the right))\b"
                   r"|\bsponsor (your|candidates|applicants|the right|exceptional|qualified|eligible)\b"
                   r"|\b(your|dein\w*) (own )?(visa|visum|work permit|immigration|arbeitserlaubnis|aufenthalt\w*|relocation|umzug)\b", ANY)
# a job that is about visas
TITLE = re.compile(r"\bimmigration\b|\bvisas?\b|\bglobal mobility\b|\b(mobility|relocation) (specialist|advis[eo]r|consultant|coordinator|manager)\b|\binternational (student|scholar)\w*"
                   r"|\baufenthalt\w*|\bausländer\w*|\beinbürger\w*|\bmigrationsrecht\w*|\bsponsor(ship)? (licen[cs]e|compliance)\b|\bUKVI\b", ANY)
# visas for the people the job serves, or named as the job's own task
SERVES = re.compile(_VISA + r"[^.\n•|]{0,40}\b(for|of|to|with|from|by|für|von) ([\w'’-]+ ){0,3}" + _THEM
                    + r"|\b" + _THEM + r"[^.\n•|]{0,45}" + _VISA
                    + r"|\b(immigration|visa) (cases?|casework|caseload|matters|petitions?)\b|\berteilung\b[^.\n]{0,60}" + _VISA, ANY)
TASK = re.compile(r"\byou(['’]ll| will)(?!\W+(also )?(get|have|receive|enjoy|benefit|find|be (offered|supported|given|provided|eligible)))[^.\n]{0,70}"
                  r"\b(work on|support(ing)?|assist(ing)?|manag\w+|handl\w+|process(ing)?|prepar\w+|advis\w+|coordinat\w+|help(ing)?|review\w*|draft\w*|responsible)\b[^.\n]{0,60}" + _VISA
                  + r"|\b((übernehmen|bearbeiten|prüfen|entscheiden|beraten) sie|du (übernimmst|bearbeitest|prüfst|berätst))\b[^.\n]{0,90}" + _VISA, ANY)


def others(sentence: str, title: str = "") -> bool:
    """True when the sentence is about other people's visas, so it is no offer to the person hired."""
    if PLAIN.search(sentence):
        return False
    return bool(TITLE.search(title or "") or SERVES.search(sentence) or TASK.search(sentence))
