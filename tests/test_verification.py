"""Unit tests for vCard, JSON-LD firm bio parsing, email pattern inference, and gateway detection."""

from backend.verification.email_verifier import (
    apply_email_pattern,
    detect_mail_gateway,
    infer_pattern_from_samples,
    verify_professional_email,
)
from backend.verification.identity import parse_firm_bio_html, parse_vcard_text, split_name


SAMPLE_VCARD = """BEGIN:VCARD
VERSION:3.0
FN:Jane A. Doe
ORG:Sterling Vance LLP;
TITLE:Partner, AI & Privacy
EMAIL;TYPE=INTERNET;TYPE=WORK:jane.doe@sterlingvance.com
END:VCARD
"""

SAMPLE_BIO_HTML = """
<html>
  <head>
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@type": "Person",
      "name": "Jane A. Doe",
      "jobTitle": "Partner",
      "worksFor": {"@type": "Organization", "name": "Sterling Vance LLP"},
      "email": "mailto:jane.doe@sterlingvance.com"
    }
    </script>
  </head>
  <body>
    <h1>Jane A. Doe</h1>
    <p>Bar Admissions: Admitted in New York and California.</p>
    <a href="/downloads/jane-doe.vcf">Download vCard</a>
    <a href="mailto:jane.doe@sterlingvance.com">Email Jane</a>
  </body>
</html>
"""


def test_split_name_handles_suffixes_and_middle_initials():
    assert split_name("Jane A. Doe, Esq.") == ("Jane", "Doe")
    assert split_name("Oliver Roberts") == ("Oliver", "Roberts")
    assert split_name("Robert Q. Klamser, Chief Innovation Officer, Stretto [Sponsored Post]") == ("Robert", "Klamser")


async def test_confidence_gate_withholds_guess_on_unverified_domain():
    res = await verify_professional_email(
        candidate_name="Robert Klamser",
        firm_domain="rebrand.ly",
        direct_candidates=[],
        domain_verified=False,
        is_us_attorney=False,
    )
    assert res.email == ""
    assert res.confidence == "unverified"
    assert res.method == "manual_lookup_required"


def test_parse_vcard_and_firm_bio_html():
    vcf = parse_vcard_text(SAMPLE_VCARD)
    assert vcf["email"] == "jane.doe@sterlingvance.com"
    assert vcf["title"] == "Partner, AI & Privacy"

    bio = parse_firm_bio_html(SAMPLE_BIO_HTML, "https://sterlingvance.com/people/jane-doe", "Jane A. Doe")
    assert bio["matched"] is True
    assert bio["title"] == "Partner"
    assert "jane.doe@sterlingvance.com" in bio["emails"]
    assert bio["vcard_url"] == "https://sterlingvance.com/downloads/jane-doe.vcf"
    assert "New York" in bio["jurisdictions"]
    assert "California" in bio["jurisdictions"]


def test_email_pattern_inference_and_gateway_detection():
    pattern = infer_pattern_from_samples(["john.smith@firm.com", "amy.lee@firm.com"], "firm.com")
    assert pattern == "first.last"
    assert apply_email_pattern("Elena", "Vance", "firm.com", pattern) == "elena.vance@firm.com"

    gw, catch_all = detect_mail_gateway(["mxa-001234.gslb.pphosted.com"])
    assert "Proofpoint" in gw
    assert catch_all is True

    gw2, catch_all2 = detect_mail_gateway(["aspmx.l.google.com"])
    assert "Google Workspace" in gw2
    assert catch_all2 is False
