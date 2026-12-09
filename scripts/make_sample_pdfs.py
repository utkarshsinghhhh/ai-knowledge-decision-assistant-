"""Generate the demo policy PDFs (2 organizations x 3 documents).

Run: python -m scripts.make_sample_pdfs
Output: sample_data/northfield/*.pdf, sample_data/crescent/*.pdf
"""

from __future__ import annotations

import pathlib

from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "sample_data"

STYLES = {
    "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=19, leading=23, spaceAfter=4),
    "meta": ParagraphStyle("meta", fontName="Helvetica", fontSize=9.5, leading=13, textColor="#555555", spaceAfter=16),
    "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=13, leading=17, spaceBefore=12, spaceAfter=7),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=11, leading=18.5, spaceAfter=8, alignment=TA_JUSTIFY),
}


# The built-in Helvetica font is WinAnsi-only: the rupee sign and typographic
# dashes would be embedded as boxes and later cited as "?/box" text. Normalize
# demo content to ASCII so extracted snippets stay clean.
_PDF_TRANSLATION = str.maketrans(
    {
        "\u20b9": "Rs. ",
        "\u2013": "-",
        "\u2014": "-",
        "\u2011": "-",
        "\u00b7": "|",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00a0": " ",
        "\u202f": " ",
    }
)


def _pdf_text(text: str) -> str:
    return text.translate(_PDF_TRANSLATION)


def _decorate(canv: canvas.Canvas, doc) -> None:
    canv.saveState()
    canv.setFont("Helvetica", 8)
    canv.setFillColorRGB(0.42, 0.45, 0.50)
    canv.drawString(2 * cm, 1.15 * cm, getattr(doc, "_doc_label", "Policy document"))
    canv.drawRightString(A4[0] - 2 * cm, 1.15 * cm, f"Page {doc.page}")
    canv.setStrokeColorRGB(0.88, 0.90, 0.94)
    canv.line(2 * cm, 1.45 * cm, A4[0] - 2 * cm, 1.45 * cm)
    canv.restoreState()


def build_pdf(path: pathlib.Path, title: str, subtitle: str, label: str, blocks: list[tuple[str, str]]) -> None:
    title = _pdf_text(title)
    subtitle = _pdf_text(subtitle)
    label = _pdf_text(label)
    blocks = [(kind, _pdf_text(text)) for kind, text in blocks]
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
        title=title,
        author="Office of the Registrar",
    )
    doc._doc_label = label
    story = [Paragraph(title, STYLES["title"]), Paragraph(subtitle, STYLES["meta"])]
    for kind, text in blocks:
        if kind == "h1":
            story.append(Paragraph(text, STYLES["h1"]))
        elif kind == "break":
            story.append(PageBreak())
        else:
            story.append(Paragraph(text, STYLES["body"]))
    story.append(Spacer(1, 0.6 * cm))
    story.append(
        Paragraph(
            "<i>This is demonstration content generated for the AskDocs engineering assignment. "
            "It is not a real institutional policy.</i>",
            ParagraphStyle("note", parent=STYLES["meta"], fontSize=8.5),
        )
    )
    doc.build(story, onFirstPage=_decorate, onLaterPages=_decorate)


NORTHFIELD_SCHOLARSHIP = [
    ("h1", "1. Purpose and Scope"),
    ("p", "<b>1.1</b> These rules govern all scholarships and financial aid administered by the Office of Financial Aid at Northfield University for the academic year 2026–27. They apply to every student enrolled full-time in an undergraduate or postgraduate programme on the main campus."),
    ("p", "<b>1.2</b> Awards are subject to the availability of funds and to the conditions stated in this document. An award made in error, or on the basis of incorrect information, may be withdrawn and recovered."),
    ("p", "<b>1.3</b> Definitions used in this document: <b>CGPA</b> means the cumulative grade point average on a ten-point scale. <b>Attendance</b> means the percentage of scheduled contact hours attended, as recorded by faculty. A <b>full scholarship</b> means an award that covers one hundred percent of tuition."),
    ("h1", "2. Merit Scholarship"),
    ("p", "<b>2.1</b> A student is eligible for the Merit Scholarship only if all of the following conditions are satisfied: (a) the student has a CGPA of 8.0 or above at the end of the previous semester; (b) the student has completed at least two semesters, meaning the student is in the second year of study or above; (c) attendance is 75 percent or above; and (d) the student does not hold another full-tuition scholarship."),
    ("p", "<b>2.2</b> The Merit Scholarship covers 50 percent of the tuition fee for the academic year and is disbursed in two equal instalments, one per semester, after verification under Section 6."),
    ("p", "<b>2.3</b> The award is renewed annually provided the student maintains a CGPA of 8.0 or above and attendance of 75 percent or above. A student placed on academic probation is not eligible for the award during the probation period."),
    ("p", "<b>2.4</b> <b>Combined aid cap.</b> Total institutional aid awarded to a student may not exceed 50 percent of tuition in any academic year. Where a student also holds the Sports Excellence top-up described in Section 3, the Merit Scholarship is reduced so that combined institutional aid does not exceed the 50 percent cap. The combined award therefore values the merit component at 25 percent when a sports top-up of 25 percent is already held."),
    ("p", "<b>2.5</b> A first-year student who meets the CGPA and attendance conditions may apply from the beginning of the second year, because condition 2.1(b) is not satisfied during the first year."),
    ("p", "<b>2.6</b> Students who transfer from another institution are considered on the basis of credits accepted by the university. A minimum of one full semester at Northfield University is required before an award can be made."),
    ("h1", "3. Sports Excellence Top-up"),
    ("p", "<b>3.1</b> The Sports Excellence top-up is available to students who represent the university in a recognised sport at inter-university level or above. Representation must be certified by the Director of Sports."),
    ("p", "<b>3.2</b> The top-up covers 25 percent of tuition for the academic year and is disbursed with the second instalment of tuition after the certificate is verified."),
    ("p", "<b>3.3</b> The top-up may be combined with the Merit Scholarship, subject to the 50 percent combined aid cap in Section 2.4."),
    ("p", "<b>3.4</b> The sports certificate must be submitted by 15 August. Late submissions are considered in the next award cycle and are not backdated."),
    ("p", "<b>3.5</b> The top-up is not available to students who are employed by the university as sports staff, or who receive a separate athletic stipend from an external federation covering tuition."),
    ("h1", "4. Need-Based Aid"),
    ("p", "<b>4.1</b> Need-based aid is available to students whose annual family income is below ₹8,00,000. A family income certificate issued within the last six months, together with supporting documents, is required."),
    ("p", "<b>4.2</b> The award covers up to 40 percent of tuition, determined by the Scholarship Committee on the basis of declared income, the number of dependants, and documented hardship."),
    ("p", "<b>4.3</b> The application deadline for need-based aid is 31 July. Applications received after the deadline are considered only if funds remain available."),
    ("p", "<b>4.4</b> Need-based aid may be combined with the Merit Scholarship or the Sports Excellence top-up only up to the 50 percent combined aid cap. Where a student qualifies for more than one category, the Committee applies the combination that maximises support within the cap."),
    ("p", "<b>4.5</b> A student whose family income changes during the year may request a review. Reviews are conducted once per semester and never apply retrospectively."),
    ("h1", "5. Emergency Assistance"),
    ("p", "<b>5.1</b> The university provides a one-time emergency grant of ₹25,000 to a student facing a documented medical or family emergency that threatens continued enrolment."),
    ("p", "<b>5.2</b> An application must include a letter from the hostel warden or the head of department and supporting documents such as hospital records or a death certificate."),
    ("p", "<b>5.3</b> Emergency assistance is not renewable and may be granted at most once per programme. It is not counted towards the 50 percent combined aid cap."),
    ("h1", "6. Attendance, Verification and Disbursement"),
    ("p", "<b>6.1</b> Attendance is verified at the end of each semester. A student whose attendance falls below 75 percent has the next instalment suspended until attendance is restored or a condonation is approved by the Dean."),
    ("p", "<b>6.2</b> Scholarships are disbursed by bank transfer within thirty days of verification. Students must keep their bank details up to date in the student portal."),
    ("p", "<b>6.3</b> Any false statement or omission in an application leads to withdrawal of the award and recovery of amounts already paid."),
    ("h1", "7. Discipline and Appeals"),
    ("p", "<b>7.1</b> A student under disciplinary probation for unfair means in an examination, or for a serious violation of the code of conduct, is not eligible for any scholarship for that academic year."),
    ("p", "<b>7.2</b> An appeal against a scholarship decision must be filed with the Scholarship Committee within fifteen days of the decision. The Committee normally decides within thirty days and its decision is final."),
    ("h1", "8. Deadlines and Contact"),
    ("p", "<b>8.1</b> Merit renewal applications: 10 August. Sports certificates: 15 August. Need-based aid: 31 July. Emergency assistance: any time during the semester."),
    ("p", "<b>8.2</b> Questions may be addressed to the Office of Financial Aid, Room 204, Administrative Block, or to financial.aid@northfield.edu."),
    ("break", ""),
    ("h1", "Annexure A — Worked Examples"),
    ("p", "<b>A.1</b> A third-year student with CGPA 8.4, attendance 82 percent, holding a 25 percent sports top-up, and no full-tuition scholarship satisfies conditions 2.1(a) to (d). The student is eligible for the Merit Scholarship, but under 2.4 the combined award is capped at 50 percent, so the merit component is limited to 25 percent."),
    ("p", "<b>A.2</b> A first-year student with CGPA 8.9 and attendance 90 percent does not satisfy condition 2.1(b) and is therefore not eligible for the Merit Scholarship in the first year. The student may apply from the second year and may apply separately for need-based aid if family income is below ₹8,00,000."),
    ("p", "<b>A.3</b> A second-year student with CGPA 7.9 and attendance 68 percent does not meet 2.1(a) or 2.1(c) and is not eligible for the Merit Scholarship. If family income is below ₹8,00,000, the student may still receive need-based aid under Section 4."),
]


NORTHFIELD_HOSTEL = [
    ("h1", "1. Scope"),
    ("p", "<b>1.1</b> This policy governs allocation of hostel rooms, room changes, discipline, mess charges and vacation of rooms in all university hostels."),
    ("p", "<b>1.2</b> Hostel residence is a privilege and not a right. The Warden may refuse or withdraw residence in the interest of safety and order."),
    ("h1", "2. Allocation and Priorities"),
    ("p", "<b>2.1</b> Rooms are allocated once per academic year. Renewal requests are considered before fresh allocations."),
    ("p", "<b>2.2</b> Where demand exceeds supply, priority is given in the following order: students with a documented disability; students whose permanent residence is more than 300 kilometres from campus; final-year students; and students holding a sports quota seat."),
    ("p", "<b>2.3</b> Allocation is by lottery within each priority group. Allotment letters are issued through the student portal."),
    ("p", "<b>2.4</b> A student who does not occupy an allotted room within seven days without informing the Warden forfeits the allotment."),
    ("h1", "3. Room Types and Occupancy"),
    ("p", "<b>3.1</b> Single, twin-sharing and triple-sharing rooms are available. Occupancy is fixed at allocation and may not be changed without approval."),
    ("p", "<b>3.2</b> A student may not sublet a bed, keep an unauthorised occupant, or exchange rooms privately. Violations attract a fine of ₹5,000 and possible cancellation of residence."),
    ("h1", "4. Room Change Procedure"),
    ("p", "<b>4.1</b> A room change request must be filed on <b>Form H-4</b>, available at the hostel office and the student portal, stating the reason and the preferred room."),
    ("p", "<b>4.2</b> The form requires the recommendation of the Warden of the current hostel and approval of the Chief Warden. Room changes are normally processed within <b>seven working days</b>."),
    ("p", "<b>4.3</b> During a semester, room changes are considered only for documented medical or security reasons. Preference or convenience is not a valid ground mid-semester."),
    ("p", "<b>4.4</b> A student must complete the checkout inspection and clear dues before moving. Keys must be returned on the day of the move."),
    ("h1", "5. Curfew and Discipline"),
    ("p", "<b>5.1</b> The hostel curfew is <b>22:30</b>. Students must sign the late-entry register after curfew and give a reason."),
    ("p", "<b>5.2</b> A first late entry without a valid reason attracts a fine of ₹200; repeat entries attract ₹500 each and a warning letter."),
    ("p", "<b>5.3</b> Visitors are permitted in common areas between 09:00 and 20:00. Overnight visitors are not permitted in resident rooms."),
    ("p", "<b>5.4</b> Possession of alcohol, narcotics, or any weapon is prohibited and is referred to the Disciplinary Committee."),
    ("h1", "6. Mess Charges and Refunds"),
    ("p", "<b>6.1</b> Mess charges are billed monthly and are payable by the fifth day of the following month."),
    ("p", "<b>6.2</b> A student vacating the hostel with at least fifteen days' written notice receives a pro-rata refund of the unused mess advance for full weeks remaining."),
    ("p", "<b>6.3</b> Absence for less than seven continuous days does not reduce mess charges. Absence for medical reasons certified by the university medical officer is refunded pro-rata."),
    ("h1", "7. Damages and Security Deposit"),
    ("p", "<b>7.1</b> A refundable security deposit of ₹10,000 is collected at admission."),
    ("p", "<b>7.2</b> The deposit is refunded within forty-five days of vacating, after deduction for damages, missing items, and unpaid dues."),
    ("p", "<b>7.3</b> Common-area damages are charged equally to the residents of the floor where the responsible person cannot be identified."),
    ("h1", "8. Vacating and Clearance"),
    ("p", "<b>8.1</b> A vacating student must submit the clearance form, return keys and hostel property, and settle all dues."),
    ("p", "<b>8.2</b> Failure to complete clearance within the stated date results in a daily charge of ₹500 until clearance is completed."),
    ("h1", "9. Contact"),
    ("p", "<b>9.1</b> The Chief Warden's office is located in Block C and is open from 09:00 to 17:00 on working days."),
]


NORTHFIELD_EXAMS = [
    ("h1", "1. Scope and Principles"),
    ("p", "<b>1.1</b> This code governs attendance, examinations, evaluation, progression and disciplinary action for all programmes."),
    ("p", "<b>1.2</b> Examinations are conducted to certify that a student has achieved the stated learning outcomes. Fairness, confidentiality and consistency are mandatory."),
    ("h1", "2. Attendance Requirement"),
    ("p", "<b>2.1</b> A student must have at least <b>75 percent</b> attendance in a course to be permitted to sit the end-semester examination."),
    ("p", "<b>2.2</b> Absence on medical grounds is excluded from the attendance calculation only if a medical certificate from a registered practitioner is submitted within seven days of returning to class."),
    ("p", "<b>2.3</b> The Dean may condone a shortfall of up to ten percentage points for documented reasons such as hospitalisation, bereavement, or representation of the university in an approved event."),
    ("p", "<b>2.4</b> A student whose attendance remains below the requirement after condonation is not permitted to sit the examination and must repeat the course."),
    ("h1", "3. Registration and Hall Tickets"),
    ("p", "<b>3.1</b> Students must register for examinations through the portal by the published deadline. Late registration attracts a fee of ₹1,000 per course."),
    ("p", "<b>3.2</b> A hall ticket is issued only when attendance, registration and fee conditions are satisfied. Entry without a hall ticket is not permitted."),
    ("h1", "4. Re-examination and Backlogs"),
    ("p", "<b>4.1</b> A student who fails a course may appear for the supplementary examination held within six weeks of the result declaration."),
    ("p", "<b>4.2</b> A supplementary examination fee of ₹1,000 per course applies. A maximum of two attempts is permitted for any course."),
    ("p", "<b>4.3</b> The better of the two attempts counts for progression, but the transcript records both attempts."),
    ("h1", "5. Progression"),
    ("p", "<b>5.1</b> To be promoted to the next academic year, a student must have cleared at least 60 percent of the credits prescribed for the current year."),
    ("p", "<b>5.2</b> A student who fails in two or more courses in a semester must repeat those courses in the next semester in which they are offered. The student does not repeat the entire semester but must clear the courses before promotion."),
    ("p", "<b>5.3</b> A student who fails to clear 60 percent of credits after two attempts is placed on academic probation and counselled by the department."),
    ("h1", "6. Unfair Means"),
    ("p", "<b>6.1</b> Possession of unauthorised material, communication with another candidate, impersonation, or use of a prohibited device constitutes unfair means."),
    ("p", "<b>6.2</b> On a first confirmed offence, the examination in that course is cancelled and the student receives zero. The matter is referred to the Unfair Means Committee."),
    ("p", "<b>6.3</b> A second confirmed offence results in suspension for one semester. Impersonation results in expulsion from the programme."),
    ("p", "<b>6.4</b> The Committee must give the student an opportunity to be heard before imposing a penalty."),
    ("h1", "7. Revaluation and Grievances"),
    ("p", "<b>7.1</b> A student may request revaluation of a theory paper within ten days of the result, on payment of ₹500 per course."),
    ("p", "<b>7.2</b> Revaluation is limited to checking for evaluation errors and total errors. It is not a re-assessment of academic judgement."),
    ("p", "<b>7.3</b> Grievances not resolved by the department may be escalated to the Examination Grievance Committee within thirty days."),
    ("h1", "8. Contact"),
    ("p", "<b>8.1</b> The Examination Cell is located on the ground floor of the Academic Block and can be reached at exams@northfield.edu."),
]


CRESCENT_SCHOLARSHIP = [
    ("h1", "1. Scope"),
    ("p", "<b>1.1</b> This policy governs institute scholarships at Crescent Institute of Technology (CIT) for the academic year 2026–27."),
    ("p", "<b>1.2</b> Institute scholarships are distinct from government schemes. A student may hold a government scheme and an institute scholarship only where the government scheme expressly permits it."),
    ("h1", "2. Merit-cum-Means Scholarship (MCM)"),
    ("p", "<b>2.1</b> The MCM scholarship is available only to students in the <b>final year</b> of their programme who satisfy all of the following: (a) CGPA of <b>8.5 or above</b>; (b) annual family income of <b>₹6,00,000 or below</b>; and (c) no other institute scholarship."),
    ("p", "<b>2.2</b> The award covers <b>40 percent</b> of tuition and is disbursed in the odd semester after verification."),
    ("p", "<b>2.3</b> Applicants must submit an income certificate, the last two years' income tax returns of the guardian, and a self-declaration of other scholarships."),
    ("p", "<b>2.4</b> Students in the pre-final year are not eligible, even if they meet the CGPA and income conditions. They may apply in the final year."),
    ("h1", "3. Sports Quota Scholarship"),
    ("p", "<b>3.1</b> The sports quota scholarship is available to students who have represented the state or the nation in a recognised sport in the last three years, certified by the relevant federation."),
    ("p", "<b>3.2</b> The award covers <b>30 percent</b> of tuition."),
    ("p", "<b>3.3</b> The sports quota scholarship <b>cannot be combined</b> with the MCM scholarship or with the girl student merit scholarship. A student who becomes eligible for more than one must choose one in writing."),
    ("h1", "4. Girl Student Merit Scholarship"),
    ("p", "<b>4.1</b> Female students with a CGPA of 8.0 or above are eligible for a 20 percent tuition scholarship, in any year of study."),
    ("p", "<b>4.2</b> The award is not available to students who hold the sports quota scholarship or the MCM scholarship."),
    ("h1", "5. General Conditions"),
    ("p", "<b>5.1</b> All scholarship holders must maintain attendance of at least <b>80 percent</b> and a CGPA at or above the threshold for their category."),
    ("p", "<b>5.2</b> A student under disciplinary action, including for hostel indiscipline, is not eligible for the year in which the action is taken."),
    ("p", "<b>5.3</b> Scholarships are suspended for a semester abroad and resumed on return, subject to the same conditions."),
    ("h1", "6. Application and Timeline"),
    ("p", "<b>6.1</b> Applications are submitted through the scholarship portal between 1 July and 31 July."),
    ("p", "<b>6.2</b> Verification is completed by 20 August and disbursement by 15 September."),
    ("p", "<b>6.3</b> Late applications are not accepted. Incomplete applications are rejected without further notice."),
    ("h1", "7. Appeals"),
    ("p", "<b>7.1</b> An appeal may be filed within ten days of the decision with the Dean of Student Welfare."),
    ("p", "<b>7.2</b> The appellate authority may remand a case to the committee or decide it directly. Its decision is final."),
    ("h1", "8. Contact"),
    ("p", "<b>8.1</b> The scholarship office is in Room 12, Administrative Block, and can be reached at scholarships@crescent.ac.in."),
]


CRESCENT_FEES = [
    ("h1", "1. Scope"),
    ("p", "<b>1.1</b> This policy governs refunds of tuition, hostel and mess fees on withdrawal, cancellation of admission, or graduation."),
    ("p", "<b>1.2</b> Refunds are calculated from the date on which the written withdrawal request is received by the admissions office, not from the date of the last class attended."),
    ("h1", "2. Tuition Fee Refund Schedule"),
    ("p", "<b>2.1</b> The tuition fee refund schedule for the academic year 2026–27 is as follows:"),
    ("p", "<b>(a)</b> Withdrawal on or before <b>15 July</b>: 100 percent refund.<br/><b>(b)</b> Withdrawal between <b>16 July and 31 July</b>: 80 percent refund.<br/><b>(c)</b> Withdrawal between <b>1 August and 15 August</b>: 50 percent refund.<br/><b>(d)</b> Withdrawal after <b>15 August</b>: no refund."),
    ("p", "<b>2.2</b> The refund percentage applies to the tuition fee only. Examination fees, registration fees and library deposits are non-refundable."),
    ("p", "<b>2.3</b> Where a student has paid in instalments, refunds are computed on the total tuition fee payable for the year, and any outstanding amount is adjusted before payment."),
    ("h1", "3. Hostel and Mess"),
    ("p", "<b>3.1</b> Hostel fees follow the same schedule as tuition in Section 2."),
    ("p", "<b>3.2</b> Mess advance is refunded pro-rata for full weeks not consumed, less a deduction of ₹1,000 for administrative costs."),
    ("p", "<b>3.3</b> A student vacating the hostel must complete clearance before the mess refund is processed."),
    ("h1", "4. Security Deposit"),
    ("p", "<b>4.1</b> The security deposit of ₹15,000 is refundable within forty-five days after clearance, less deductions for damages and unpaid dues."),
    ("p", "<b>4.2</b> Deposits unclaimed after two years are transferred to the institute's student welfare fund."),
    ("h1", "5. Application Process"),
    ("p", "<b>5.1</b> A refund request must be made on <b>Form FR-1</b> with original fee receipts attached."),
    ("p", "<b>5.2</b> Requests are processed within <b>21 working days</b> of a complete application. Incomplete applications are returned."),
    ("p", "<b>5.3</b> Refunds are paid only to the bank account registered in the student portal."),
    ("h1", "6. Special Cases"),
    ("p", "<b>6.1</b> Withdrawal for documented medical reasons after 15 August may be considered by the Dean for a partial refund of up to 25 percent. Such cases are decided individually."),
    ("p", "<b>6.2</b> No refund is available for disciplinary expulsion."),
    ("p", "<b>6.3</b> Students who cancel admission before the academic year begins under Section 2.1(a) receive a full refund of tuition within 21 working days."),
    ("h1", "7. Contact"),
    ("p", "<b>7.1</b> The accounts office is located in the Administrative Block and is open from 10:00 to 16:00 on working days."),
]


CRESCENT_LIBRARY_IT = [
    ("h1", "1. Scope"),
    ("p", "<b>1.1</b> This policy governs library lending, fines, computing facilities, network use and sanctions at Crescent Institute of Technology."),
    ("h1", "2. Borrowing"),
    ("p", "<b>2.1</b> A student may borrow up to <b>four books</b> at a time for a period of <b>fourteen days</b>."),
    ("p", "<b>2.2</b> Each book may be renewed twice for seven days, provided it has not been reserved by another reader."),
    ("p", "<b>2.3</b> Reference books, journals and theses are for in-library use only and may not be borrowed."),
    ("p", "<b>2.4</b> A student with overdue books may not borrow further items until the dues are cleared."),
    ("h1", "3. Fines and Lost Books"),
    ("p", "<b>3.1</b> An overdue fine of <b>₹5 per day per book</b> applies, capped at ₹200 per book."),
    ("p", "<b>3.2</b> A lost book must be replaced with a new copy of the same edition, or the current market price paid plus a 20 percent processing charge."),
    ("p", "<b>3.3</b> Damaged books are charged according to the extent of damage, as assessed by the librarian."),
    ("h1", "4. Library Hours"),
    ("p", "<b>4.1</b> The library is open from <b>08:00 to 22:00</b> on working days and from 09:00 to 17:00 on Saturdays. It is closed on public holidays."),
    ("p", "<b>4.2</b> The reading hall remains open until midnight during the examination period."),
    ("h1", "5. Computing Facilities"),
    ("p", "<b>5.1</b> Every student receives a unique network account. Credentials must not be shared, and the account holder is responsible for all activity under the account."),
    ("p", "<b>5.2</b> Computer laboratories are available from <b>08:00 to 20:00</b> on working days. Laboratory access outside these hours requires faculty approval."),
    ("p", "<b>5.3</b> Each student has a printing quota of <b>100 pages per semester</b>. Additional pages are charged at ₹2 per page."),
    ("p", "<b>5.4</b> Installing unauthorised software on laboratory machines is prohibited."),
    ("h1", "6. Network Use"),
    ("p", "<b>6.1</b> The campus network may not be used for unauthorised access, cryptocurrency mining, or distribution of copyrighted material."),
    ("p", "<b>6.2</b> Connecting personal routers or unauthorised wireless access points is prohibited."),
    ("p", "<b>6.3</b> Network logs are retained for ninety days for security purposes."),
    ("h1", "7. Sanctions"),
    ("p", "<b>7.1</b> A first violation results in a written warning. A second violation results in suspension of library or laboratory privileges for fifteen days."),
    ("p", "<b>7.2</b> A serious violation, including network abuse or theft of library material, may result in a ban for the semester and referral to the Disciplinary Committee."),
    ("h1", "8. Support"),
    ("p", "<b>8.1</b> The IT help desk is located on the first floor of the library building and is open from 09:00 to 18:00 on working days."),
]


DOCUMENTS = [
    (
        OUT / "northfield" / "Scholarship_Rules_2026.pdf",
        "Northfield University — Scholarship Rules 2026",
        "Office of Financial Aid · Academic year 2026–27 · Document ref: NU/FA/2026/04",
        "Northfield University · Scholarship Rules 2026",
        NORTHFIELD_SCHOLARSHIP,
    ),
    (
        OUT / "northfield" / "Hostel_Allocation_Policy.pdf",
        "Northfield University — Hostel Allocation Policy",
        "Office of the Chief Warden · Revised July 2026 · Document ref: NU/HST/2026/02",
        "Northfield University · Hostel Allocation Policy",
        NORTHFIELD_HOSTEL,
    ),
    (
        OUT / "northfield" / "Examination_Code_of_Conduct.pdf",
        "Northfield University — Examination Code of Conduct",
        "Examination Cell · Academic year 2026–27 · Document ref: NU/EX/2026/01",
        "Northfield University · Examination Code of Conduct",
        NORTHFIELD_EXAMS,
    ),
    (
        OUT / "crescent" / "CIT_Scholarship_Policy.pdf",
        "Crescent Institute of Technology — Scholarship Policy",
        "Dean of Student Welfare · Academic year 2026–27 · Ref: CIT/SW/2026/07",
        "Crescent Institute of Technology · Scholarship Policy",
        CRESCENT_SCHOLARSHIP,
    ),
    (
        OUT / "crescent" / "CIT_Fee_Refund_Policy.pdf",
        "Crescent Institute of Technology — Fee Refund Policy",
        "Accounts Office · Academic year 2026–27 · Ref: CIT/ACC/2026/03",
        "Crescent Institute of Technology · Fee Refund Policy",
        CRESCENT_FEES,
    ),
    (
        OUT / "crescent" / "CIT_Library_and_IT_Policy.pdf",
        "Crescent Institute of Technology — Library and IT Policy",
        "Library and IT Services · Revised June 2026 · Ref: CIT/LIB/2026/05",
        "Crescent Institute of Technology · Library and IT Policy",
        CRESCENT_LIBRARY_IT,
    ),
]


def main() -> None:
    for path, title, subtitle, label, blocks in DOCUMENTS:
        build_pdf(path, title, subtitle, label, blocks)
        print(f"generated {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
