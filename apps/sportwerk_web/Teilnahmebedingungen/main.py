from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_LOGO_PATH = BASE_DIR / "logo.png"
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5-mini")


@dataclass(frozen=True)
class ParticipationDocuments:
    terms_path: Path
    caption_path: Path | None
    question: str
    caption: str | None


def safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^\w\- ]+", "", value.strip(), flags=re.UNICODE)
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned or "Teilnahmebedingungen"


def parse_game_day(value: str | date) -> date:
    if isinstance(value, date):
        return value
    value = value.strip()
    for date_format in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(value, date_format).date()
        except ValueError:
            continue
    raise ValueError("Bitte gib das Spieldatum im Format TT.MM.JJJJ oder JJJJ-MM-TT an.")


def get_openai_client():
    from openai import OpenAI

    return OpenAI()


def create_question(club_name: str, game_day: date, client=None) -> str:
    client = client or get_openai_client()
    response = client.responses.create(
        model=OPENAI_MODEL,
        input=(
            "Erstelle eine kurze, kreative und ansprechende Frage fuer ein Social Media "
            f"Gewinnspiel fuer das Heimspiel des {club_name} am {game_day:%d.%m.%Y}. "
            "Die Frage soll leicht sein, gut loesbar fuer Fans, maximal einen Satz lang sein, "
            "spannend und unterhaltsam formuliert sein sowie Fans aktivieren und zur Teilnahme "
            "motivieren. Sie soll kein langweiliges Trivia sein, sondern einen Bezug zu Emotion, "
            "Fanwissen oder bekannten Vereinsfakten haben. Wichtig ist, dass die Frage eindeutig "
            "formuliert ist und keine Mehrdeutigkeit zulaesst. Es darf nur genau eine objektiv "
            "richtige Antwort geben. Vermeide Fragen zur Gruendung und verwende keine Gedankenstriche. "
            "Gib ausschliesslich die Frage aus, ohne zusaetzliche Erklaerungen."
        ),
    )
    return response.output_text.strip()


def create_caption(club_name: str, game_day: date, client=None) -> str:
    client = client or get_openai_client()
    response = client.responses.create(
        model=OPENAI_MODEL,
        input=(
            "Erstelle eine kurze, kreative und ansprechende Caption fuer einen Social Media Post "
            f"zum Heimspiel des {club_name} am {game_day:%d.%m.%Y}. Die Caption soll emotional, "
            "aktivierend und fan-nah formuliert sein, sodass sie die Vorfreude auf das Spiel "
            "steigert und zur Interaktion motiviert. Sie soll maximal 2 bis 3 kurze Saetze lang "
            "sein und eine klare Call-to-Action enthalten. Gib ausschliesslich die Caption aus, "
            "ohne zusaetzliche Erklaerungen."
        ),
    )
    return response.output_text.strip()


def add_body_paragraph(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph()
    run = paragraph.add_run(text)
    run.font.size = Pt(7)
    run.font.name = "Calibri"
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE


def add_bold_paragraph(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph()
    run = paragraph.add_run(text)
    run.font.size = Pt(7)
    run.bold = True
    run.font.name = "Calibri"
    paragraph.paragraph_format.space_after = Pt(6)


def configure_terms_document(doc: Document, club_name: str, logo_path: Path) -> None:
    section = doc.sections[0]
    header = section.header

    section.top_margin = Cm(1.5)
    section.bottom_margin = Cm(2)
    section.left_margin = Cm(2)
    section.right_margin = Cm(2)

    sect_pr = section._sectPr
    columns = sect_pr.xpath("./w:cols")
    columns = columns[0] if columns else OxmlElement("w:cols")
    if columns.getparent() is None:
        sect_pr.append(columns)
    columns.set(qn("w:num"), "2")

    table = header.add_table(rows=1, cols=2, width=Cm(19))
    table.autofit = False
    cell_left = table.cell(0, 0)
    cell_left.width = Cm(15)
    run_left = cell_left.paragraphs[0].add_run(f'Teilnahmebedingungen für das Gewinnspiel „Heimspieltickets ({club_name})“')
    run_left.font.size = Pt(10)
    run_left.bold = True
    run_left.font.name = "Calibri"

    cell_right = table.cell(0, 1)
    cell_right.width = Cm(5)
    paragraph_right = cell_right.paragraphs[0]
    paragraph_right.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if logo_path.exists():
        paragraph_right.add_run().add_picture(str(logo_path), width=Cm(2))


def build_terms_document(
    club_name: str, opponent: str, game_day: date, question: str, output_path: Path,
    logo_path: Path = DEFAULT_LOGO_PATH,
) -> Path:
    contest_start = game_day - timedelta(days=5)
    contest_end = contest_start + timedelta(days=2)
    claim_deadline = contest_end + timedelta(days=1)
    creation_date = date.today()
    doc = Document()
    configure_terms_document(doc, club_name, logo_path)

    add_bold_paragraph(doc, f'Diese Teilnahmebedingungen gelten für das Gewinnspiel „Heimspieltickets ({club_name})“ über Instagram und Facebook (im Folgenden als „Gewinnspiel“ bezeichnet).')
    add_body_paragraph(doc, 'Das Gewinnspiel wird ausschließlich gemeinsam von der Sächsischen Lotto-GmbH, Oststraße 105, 04299 Leipzig, und der Die Sportwerk GmbH, Stechgrundstraße 2a, 01324 Dresden, veranstaltet und organisiert und steht in keinerlei Verbindung zu Instagram und Facebook, es wird in keiner Weise von Instagram und Facebook gesponsert, unterstützt oder organisiert. Dementsprechend steht Instagram und Facebook weder als Ansprechpartner für das Gewinnspiel zur Verfügung, noch werden seitens des Teilnehmers irgendwelche Ansprüche gegen Instagram und Facebook begründet. Davon unberührt bleiben die Nutzung von Instagram und Facebook und die dafür geltenden Instagram- sowie Facebook-Nutzungsbedingungen.')
    add_body_paragraph(doc, f'Das Gewinnspiel findet vom {contest_start:%d.%m.%Y} bis {contest_end:%d.%m.%Y} statt.')
    add_bold_paragraph(doc, 'Teilnahme')
    add_body_paragraph(doc, 'An der Verlosung nehmen alle Teilnehmer über Instagram und Facebook teil, die auf der Sachsenlotto-Instagram-Seite https://www.instagram.com/sachsenlotto und Sachsenlotto-Facebook-Seite https://www.facebook.com/sachsenlotto rechtzeitig bis zum Abgabeschluss folgende Frage in den Kommentaren beantworten: ' + question)
    add_body_paragraph(doc, 'Jeder Teilnehmer ist an der Verlosung nur mit einem Kommentar teilnahmeberechtigt. Die Teilnahme an dem Gewinnspiel ist unabhängig von der Teilnahme an den Lotterien und Wetten der Sächsischen Lotto-GmbH. Teilnahmeberechtigt sind nur Personen über 18 Jahre mit Wohnsitz in Sachsen. Ausgenommen von der Teilnahme sind Mitarbeiter der Sächsischen Lotto-GmbH, Mitarbeiter der Die Sportwerk GmbH und Mitarbeiter der Unternehmen, die an der Abwicklung des Gewinnspiels beteiligt sind.')
    add_body_paragraph(doc, 'Der Teilnehmer am Gewinnspiel ist mit seinem Kommentar auf den Gewinnspiel-POST bzw. Mitteilung seiner persönlichen Daten im Gewinnfall via „persönliche Nachricht“ damit einverstanden, dass die Sächsische Lotto-GmbH und Die Sportwerk GmbH seinen Namen und seine E-Mail-Adresse zur Durchführung des Gewinnspiels verwendet.')
    add_body_paragraph(doc, 'Jeder Teilnehmer am Gewinnspiel ist für die von ihm gelieferten Inhalte verantwortlich. Der Teilnehmer darf nicht mit einem Kommentar teilnehmen, der gegen die guten Sitten oder sonst gegen geltendes Recht oder Rechte Dritter (insbesondere Urheber-, Marken-, Persönlichkeits- und Namensrechte Dritter) verstößt. Es dürfen insbesondere keine Kommentare eingestellt werden, die strafrechtlich relevante, pornografische, jugendgefährdende, ordnungswidrige, rassistische, gewaltverherrlichende oder solche Inhalte haben, die Persönlichkeitsrechte Dritter verletzen können.')
    add_body_paragraph(doc, 'Verstößt der Teilnehmer gegen die vorstehenden Bestimmungen und verletzen die Sächsische Lotto-GmbH bzw. die Die Sportwerk GmbH durch den Kommentar des Teilnehmers Rechte Dritter oder geltendes Recht, hat der Teilnehmer die Sächsische Lotto-GmbH von der Haftung freizustellen einschließlich angemessener Kosten der außergerichtlichen und gerichtlichen Rechtsverteidigung.')
    add_body_paragraph(doc, 'Es liegt im Ermessen der Sächsischen Lotto-GmbH und der Die Sportwerk GmbH, Teilnehmer ohne Angabe von Gründen jederzeit von der Teilnahme an dem Gewinnspiel auszuschließen, ohne Anhörung Kommentare zu sperren oder zu löschen oder die Aushändigung des Gewinns abzulehnen, insbesondere dann, wenn der Teilnehmer oder der Kommentar gegen diese Teilnahmebedingungen oder gesetzliche Regelungen verstoßen oder ein entsprechender Verstoß nicht ausgeschlossen werden kann, unvollständige und/oder unwahre Angaben gemacht wurden oder ein Manipulationsverdacht vorliegt.')
    add_bold_paragraph(doc, 'Verlosung')
    add_body_paragraph(doc, f'Es werden zwei Gewinne von Sachsenlotto verlost. Ein Gewinn umfasst zwei Eintrittskarten für das Spiel {club_name} gegen {opponent} am {game_day:%d.%m.%Y}. Es werden keine Sitzplätze garantiert. Eine Barauszahlung, ein Umtausch oder eine Übertragung des Gewinns sind ausgeschlossen.')
    add_body_paragraph(doc, 'An der Verlosung nehmen alle Kommentare über https://www.instagram.com/sachsenlotto und https://www.facebook.com/sachsenlotto teil, die auf den Gewinnspiel-POST „Heimspiel“ bis zum ' + f'{contest_end:%d.%m.%Y}, 12:00 Uhr (Abgabetermin) eingestellt wurden. Sachsenlotto behält sich das Recht vor, den Beitrag bei Vorliegen technischer Fehler oder inhaltlicher Unrichtigkeiten (z.B. Grafikfehler) jederzeit zu korrigieren oder zu löschen. Ein Gewinnanspruch für bereits abgegebene Kommentare auf einem fehlerhaften und anschließend gelöschten Post besteht nicht. In diesem Fall wird zeitnah ein korrigierter Post veröffentlicht, der als neue Grundlage für die Teilnahme dient. Die Ermittlung der Gewinner findet am ' + f'{contest_end:%d.%m.%Y} um 15:00 Uhr statt.')
    add_bold_paragraph(doc, 'Gewinne')
    add_body_paragraph(doc, 'Die Sächsische Lotto-GmbH bzw. die Die Sportwerk GmbH werden die Ermittlung der Gewinner zentral am Sitz einer der Gesellschaften in Leipzig bzw. Dresden vornehmen. Die Gewinner werden bei der Verlosung nach einem Zufallsverfahren aus der Datei der Teilnehmer (KANAL-Posts) ermittelt.')
    add_body_paragraph(doc, f'Die Gewinner werden am {contest_end:%d.%m.%Y} mittels persönlicher Nachricht über Instagram und Facebook über ihren jeweiligen Gewinn und die Formalitäten informiert. Sobald der Gewinner seine Daten mitgeteilt hat, werden ihm die Gewinnübergabemodalitäten mitgeteilt.')
    add_body_paragraph(doc, f'Der Gewinn verfällt, wenn der Gewinner seine persönlichen Daten nicht oder nicht rechtzeitig bis zum {claim_deadline:%d.%m.%Y} 15:00 Uhr mitteilt oder er aufgrund unvollständiger oder unwahrer Angaben nicht oder nicht rechtzeitig über den Gewinn informiert werden kann.')
    add_bold_paragraph(doc, 'Haftung, Anwendbares Recht, Änderung')
    add_body_paragraph(doc, 'Es besteht keine Prüfungspflicht der Sächsischen Lotto-GmbH und der Die Sportwerk GmbH für die Beiträge von Instagram- und Facebook-Nutzern.')
    add_body_paragraph(doc, 'Die Sächsische Lotto-GmbH und die Die Sportwerk GmbH haften nur für Schäden, welche von ihr oder einem ihrer Erfüllungsgehilfen vorsätzlich oder grob fahrlässig oder durch die Verletzung von wesentlichen Vertragspflichten verursacht wurde. Unberührt bleiben die Haftung wegen schuldhafter Verletzung des Lebens, des Körpers und der Gesundheit und die Haftung nach dem Produkthaftungsgesetz.')
    add_body_paragraph(doc, 'Voranstehende Haftungsbeschränkung gilt insbesondere für Schäden durch Fehler, Verzögerungen oder Unterbrechungen in der Übermittlung von Daten, insbesondere bei Störungen der technischen Anlagen oder des Services sowie bei Verlust oder Löschung von Daten.')
    add_body_paragraph(doc, 'Die Sächsische Lotto-GmbH und die Die Sportwerk GmbH sind stets bemüht, eine technisch einwandfreie Qualität zu bieten und korrekte Aussagen zu treffen. Die Sächsische Lotto-GmbH und die Die Sportwerk GmbH haften jedoch nicht für Fehlaussagen (z. B. irrtümliche Aussagen zum Gewinn) oder für falsche Informationen, die durch Teilnehmer und/oder Dritte hervorgerufen oder verbreitet werden und die mit dem Gewinnspiel in Zusammenhang stehen.')
    add_body_paragraph(doc, 'Die Sächsische Lotto-GmbH und die Die Sportwerk GmbH haften ebenfalls nicht für technisch bedingte Fehler z. B. im Zusammenhang mit dem Einstellen der Kommentare oder der Gewinnentscheidung, für Diebstahl oder die Zerstörung der die Daten speichernden Systeme und/oder Speichermedien oder bei der unberechtigten Veränderung und/oder Manipulation der Daten in den Systemen und/oder auf den Speichermedien durch die Teilnehmer oder Dritte.')
    add_body_paragraph(doc, 'Jedwede Ansprüche wegen des Ausschlusses vom Gewinnspiel und der Sperrung oder Löschung von Kommentaren sind gegenüber der Sächsischen Lotto-GmbH und der Die Sportwerk GmbH ausgeschlossen.')
    add_body_paragraph(doc, 'Die Sächsische Lotto-GmbH und die Die Sportwerk GmbH behalten sich das Recht vor, das Gewinnspiel nach eigenem Ermessen und ohne vorherige Mitteilung zu beenden, zu unterbrechen oder zu ändern und/oder die Teilnahmebedingungen und/oder die Preise zu ändern, falls eingetretene Umstände einen solchen Schritt erforderlich machen und dieser für die Teilnehmer zumutbar ist. Ansprüche auf Schadenersatz wegen Nichtdurchführung oder geänderter Durchführung des Gewinnspiels sind ausgeschlossen.')
    add_body_paragraph(doc, 'Das Gewinnspiel (einschließlich dieser Teilnahmebedingungen) unterliegt deutschem Recht. Der Rechtsweg ist ausgeschlossen.')
    add_body_paragraph(doc, f'Leipzig, den {creation_date:%d.%m.%Y} Sächsische Lotto-GmbH')
    add_body_paragraph(doc, 'Die Sportwerk GmbH')
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)
    return output_path

def build_caption_document(caption: str, output_path: Path) -> Path:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Cm(3)
    section.bottom_margin = Cm(3)
    section.left_margin = Cm(3)
    section.right_margin = Cm(3)
    paragraph = doc.add_paragraph(caption)
    paragraph.paragraph_format.space_after = Pt(6)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)
    return output_path


def generate_participation_documents(
    club_name: str,
    opponent: str,
    game_day: str | date,
    output_dir: str | Path,
    question: str | None = None,
    caption: str | None = None,
    include_caption: bool = True,
    client=None,
) -> ParticipationDocuments:
    club_name = club_name.strip()
    opponent = opponent.strip()
    if not club_name:
        raise ValueError("Bitte gib einen Verein an.")
    if not opponent:
        raise ValueError("Bitte gib einen Gegner an.")

    parsed_game_day = parse_game_day(game_day)
    output_dir = Path(output_dir)
    base_name = safe_filename(club_name)

    question = question.strip() if question else create_question(club_name, parsed_game_day, client)
    caption = (caption.strip() if caption else create_caption(club_name, parsed_game_day, client)) if include_caption else None
    if not question:
        raise ValueError("Die Gewinnspielfrage ist leer.")
    if include_caption and not caption:
        raise ValueError("Die Caption ist leer.")

    terms_path = output_dir / f"Teilnahmebedingungen_{base_name}.docx"
    caption_path = output_dir / f"Caption_{base_name}.docx" if include_caption else None
    build_terms_document(club_name, opponent, parsed_game_day, question, terms_path)
    if caption_path is not None and caption is not None:
        build_caption_document(caption, caption_path)

    return ParticipationDocuments(
        terms_path=terms_path,
        caption_path=caption_path,
        question=question,
        caption=caption,
    )


def teilnahmebedingungen() -> None:
    club_name = input("Welcher Verein soll erstellt werden? ")
    opponent = input("Welcher Gegner? ")
    game_day = input("Wann ist der Gameday? ")
    result = generate_participation_documents(club_name, opponent, game_day, Path.cwd())
    print("Dokumente wurden erstellt!")
    print(result.terms_path)
    print(result.caption_path)
    print(result.question)


if __name__ == "__main__":
    teilnahmebedingungen()
