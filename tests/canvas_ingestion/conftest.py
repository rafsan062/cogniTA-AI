"""Synthetic IMS Common Cartridge builder fixtures (no private course data)."""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SyntheticCartridgeBuilder:
    """Builds minimal yet realistic Canvas IMS CC 1.1 cartridges in ``tmp_path``."""

    files: dict[str, bytes] = field(default_factory=dict)
    resources_xml: list[str] = field(default_factory=list)
    org_modules_xml: list[str] = field(default_factory=list)

    def add_file(self, relpath: str, content: bytes | str) -> SyntheticCartridgeBuilder:
        data = content.encode("utf-8") if isinstance(content, str) else content
        self.files[relpath] = data
        return self

    def add_resource(
        self,
        identifier: str,
        resource_type: str,
        file_hrefs: list[str],
        href: str | None = None,
        dependencies: list[str] | None = None,
    ) -> SyntheticCartridgeBuilder:
        href_attr = f' href="{href}"' if href else ""
        file_lines = "".join(f'\n      <file href="{f}"/>' for f in file_hrefs)
        dep_lines = "".join(
            f'\n      <dependency identifierref="{d}"/>' for d in (dependencies or [])
        )
        self.resources_xml.append(
            f'    <resource identifier="{identifier}" type="{resource_type}"{href_attr}>'
            f"{file_lines}{dep_lines}\n    </resource>"
        )
        return self

    def build_manifest(
        self,
        title: str = "CS 101 Synthetic Course",
        export_date: str = "2026-06-01",
    ) -> str:
        org_block = "\n".join(self.org_modules_xml)
        res_block = "\n".join(self.resources_xml)
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="gmanifest001"
  xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1"
  xmlns:lomimscc="http://ltsc.ieee.org/xsd/imsccv1p1/LOM/manifest">
  <metadata>
    <schema>IMS Common Cartridge</schema>
    <schemaversion>1.1.0</schemaversion>
    <lomimscc:lom>
      <lomimscc:general>
        <lomimscc:title><lomimscc:string>{title}</lomimscc:string></lomimscc:title>
      </lomimscc:general>
      <lomimscc:lifeCycle>
        <lomimscc:contribute>
          <lomimscc:date><lomimscc:dateTime>{export_date}</lomimscc:dateTime></lomimscc:date>
        </lomimscc:contribute>
      </lomimscc:lifeCycle>
      <lomimscc:rights>
        <lomimscc:copyrightAndOtherRestrictions><lomimscc:value>yes</lomimscc:value></lomimscc:copyrightAndOtherRestrictions>
        <lomimscc:description><lomimscc:string>Private (Copyrighted)</lomimscc:string></lomimscc:description>
      </lomimscc:rights>
    </lomimscc:lom>
  </metadata>
  <organizations>
    <organization identifier="org_1" structure="rooted-hierarchy">
      <item identifier="LearningModules">
{org_block}
      </item>
    </organization>
  </organizations>
  <resources>
{res_block}
  </resources>
</manifest>
"""

    def write_zip(self, dest_path: Path, title: str = "CS 101 Synthetic Course") -> Path:
        manifest_xml = self.build_manifest(title=title)
        with zipfile.ZipFile(dest_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("imsmanifest.xml", manifest_xml.encode("utf-8"))
            for relpath, data in self.files.items():
                zf.writestr(relpath, data)
        return dest_path

    def write_dir(self, dest_dir: Path, title: str = "CS 101 Synthetic Course") -> Path:
        dest_dir.mkdir(parents=True, exist_ok=True)
        (dest_dir / "imsmanifest.xml").write_text(self.build_manifest(title=title), encoding="utf-8")
        for relpath, data in self.files.items():
            target = dest_dir / relpath
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return dest_dir


def make_minimal_pdf(label: str) -> bytes:
    """Return valid PDF magic bytes with distinct content per label."""
    return f"%PDF-1.4\n% {label}\n1 0 obj <<>> endobj\n%%EOF\n".encode("utf-8")


def make_minimal_png(label: str) -> bytes:
    """Return valid PNG signature bytes with distinct payload per label."""
    return b"\x89PNG\r\n\x1a\n" + label.encode("utf-8")


def make_nested_zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in members.items():
            zf.writestr(name, content)
    return buf.getvalue()


def build_rich_synthetic_cartridge() -> SyntheticCartridgeBuilder:
    """Construct a synthetic course exercising every major Canvas IMS CC quirk."""
    b = SyntheticCartridgeBuilder()

    # Course settings
    b.add_file("course_settings/canvas_export.txt", "What did the panda say?")
    b.add_file(
        "course_settings/context.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<context_info xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <course_id>9001</course_id>
  <course_name>CS 501 Applied ML</course_name>
  <root_account_id>42</root_account_id>
  <root_account_name>Example University</root_account_name>
  <canvas_domain>canvas.example.edu</canvas_domain>
</context_info>""",
    )
    b.add_file(
        "course_settings/course_settings.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<course identifier="gcourse001" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <title>CS 501 Applied ML</title>
  <course_code>CS 501</course_code>
  <start_at>2026-01-06T08:00:00</start_at>
  <conclude_at>2026-03-21T07:00:00</conclude_at>
  <default_view>wiki</default_view>
  <license>private</license>
  <is_public>false</is_public>
  <is_public_to_auth_users>false</is_public_to_auth_users>
  <conditional_release>true</conditional_release>
</course>""",
    )
    b.add_file(
        "course_settings/module_meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<modules xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <module identifier="gmod1">
    <title>Week 1: Foundations</title>
    <workflow_state>active</workflow_state>
    <position>1</position>
    <locked>false</locked>
    <items>
      <item identifier="gitem1">
        <content_type>WikiPage</content_type>
        <workflow_state>active</workflow_state>
        <title>Week 1 Overview</title>
        <identifierref>gwiki_w1</identifierref>
        <position>1</position>
      </item>
    </items>
  </module>
</modules>""",
    )
    b.add_file(
        "course_settings/assignment_groups.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<assignmentGroups xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <assignmentGroup identifier="ggrp_hw">
    <title>Homework</title>
    <position>1</position>
    <group_weight>50.0</group_weight>
  </assignmentGroup>
  <assignmentGroup identifier="ggrp_quiz">
    <title>Quizzes</title>
    <position>2</position>
    <group_weight>50.0</group_weight>
  </assignmentGroup>
</assignmentGroups>""",
    )
    b.add_file(
        "course_settings/rubrics.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<rubrics xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <rubric identifier="grub1">
    <title>HW Rubric</title>
    <public>false</public>
    <points_possible>20.0</points_possible>
    <criteria>
      <criterion>
        <criterion_id>c1</criterion_id>
        <description>Analysis</description>
        <long_description>Explain students&amp;#39; findings.</long_description>
        <points>20.0</points>
        <ratings>
          <rating>
            <description>Full</description>
            <points>20.0</points>
          </rating>
        </ratings>
      </criterion>
    </criteria>
  </rubric>
</rubrics>""",
    )
    b.add_file(
        "course_settings/files_meta.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<fileMeta xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <folders>
    <folder path="Uploaded Media 2"><hidden>true</hidden></folder>
  </folders>
  <files>
    <file identifier="gfile_lec1_v2">
      <hidden>true</hidden>
      <display_name>Week 1 Slides-2.pdf</display_name>
      <category>uncategorized</category>
    </file>
  </files>
</fileMeta>""",
    )
    b.add_file(
        "course_settings/events.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<events xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <event>
    <title>Old Office Hours</title>
    <description>&lt;a href="https://example.zoom.us/j/123456789?pwd=SECRET99"&gt;Zoom&lt;/a&gt;</description>
  </event>
</events>""",
    )
    b.add_resource(
        "gcourse001",
        "associatedcontent/imscc_xmlv1p1/learning-application-resource",
        [
            "course_settings/course_settings.xml",
            "course_settings/module_meta.xml",
            "course_settings/assignment_groups.xml",
            "course_settings/rubrics.xml",
            "course_settings/files_meta.xml",
            "course_settings/events.xml",
            "course_settings/context.xml",
        ],
        href="course_settings/canvas_export.txt",
    )

    # Web resources (including U+202F, trailing space, exact duplicates, decorative vs educational img, nested zip)
    shared_pdf_bytes = make_minimal_pdf("Shared Project Spec v1")
    lec_v1_bytes = make_minimal_pdf("Lecture 1 older")
    lec_v2_bytes = make_minimal_pdf("Lecture 1 current")
    orphan_pdf_bytes = make_minimal_pdf("Unlinked Reading")
    unpub_pdf_bytes = make_minimal_pdf("Only linked from unpublished page")
    banner_png = make_minimal_png("banner-art")
    diagram_png = make_minimal_png("loss-curve-diagram")
    u202f_png = make_minimal_png("macos-screenshot")
    nested_zip_bytes = make_nested_zip(
        {
            "__MACOSX/._starter.ipynb": b"junk",
            "starter.ipynb": b"{}",
            "solution_key.pdf": b"%PDF-1.4\n",
        }
    )

    files_spec = [
        ("gfile_lec1_v1", "web_resources/Uploaded Media 2/Week 1 Slides .pdf", lec_v1_bytes),
        ("gfile_lec1_v2", "web_resources/Uploaded Media 2/Week 1 Slides -2.pdf", lec_v2_bytes),
        ("gfile_spec_a", "web_resources/Uploaded Media 2/ProjectSpec.pdf", shared_pdf_bytes),
        ("gfile_spec_b", "web_resources/Uploaded Media 2/ProjectSpec-1.pdf", shared_pdf_bytes),
        ("gfile_orphan", "web_resources/Papers/UnlinkedReading.pdf", orphan_pdf_bytes),
        ("gfile_unpub", "web_resources/Old/Legacy.pdf", unpub_pdf_bytes),
        ("gfile_banner", "web_resources/Template Images/course_banner.png", banner_png),
        ("gfile_diagram", "web_resources/Uploaded Media 2/bias_variance_plot.png", diagram_png),
        (
            "gfile_u202f",
            "web_resources/Uploaded Media 2/Screenshot 2026-01-15 at 5.01.46\u202fPM.png",
            u202f_png,
        ),
        ("gfile_zip", "web_resources/Uploaded Media 2/starter.zip", nested_zip_bytes),
        ("gfile_quiz4_nb", "web_resources/Uploaded Media 2/Quiz_4.ipynb", b'{"cells": []}'),
    ]
    for fid, fpath, fbytes in files_spec:
        b.add_file(fpath, fbytes)
        b.add_resource(fid, "webcontent", [fpath], href=fpath)

    # Wiki pages: front page (unmoduled active), Week 1 (module active), linked active policy page, unpublished page
    b.add_file(
        "wiki_content/home.html",
        """<html><head>
<title>Course Home</title>
<meta name="identifier" content="gwiki_home"/>
<meta name="workflow_state" content="active"/>
<meta name="front_page" content="true"/>
</head><body>
<h1>Welcome</h1>
<p>See <a href="$WIKI_REFERENCE$/pages/gwiki_policies" data-published="false">Policies</a></p>
<p>Broken link: <a href="$CANVAS_OBJECT_REFERENCE$/assignments/gmissing999" data-api-endpoint="https://canvas.example.edu/api/v1/courses/8888/assignments/123">Old HW</a></p>
</body></html>""",
    )
    b.add_resource("gwiki_home", "webcontent", ["wiki_content/home.html"], href="wiki_content/home.html")

    b.add_file(
        "wiki_content/week-1-overview.html",
        """<html><head>
<title>Week 1 Overview</title>
<meta name="identifier" content="gwiki_w1"/>
<meta name="workflow_state" content="active"/>
</head><body>
<h2>Lecture Materials</h2>
<img src="$IMS-CC-FILEBASE$/Template%20Images/course_banner.png" alt="Banner"/>
<img src="$IMS-CC-FILEBASE$/Uploaded%20Media%202/bias_variance_plot.png" alt="Bias-Variance Tradeoff"/>
<img src="$IMS-CC-FILEBASE$/Uploaded%20Media%202/Screenshot%202026-01-15%20at%205.01.46%E2%80%AFPM.png" alt="Plot"/>
<ul>
  <li><a href="$IMS-CC-FILEBASE$/Uploaded%20Media%202/Week%201%20Slides%20-2.pdf?canvas_=1&amp;canvas_qs_wrap=1">Slides</a></li>
  <li><a href="$IMS-CC-FILEBASE$/Uploaded%20Media%202/ProjectSpec.pdf">Project Spec</a></li>
  <li><a href="$IMS-CC-FILEBASE$/Papers/UnlinkedReading.pdf"></a></li>
  <li><a href="$CANVAS_OBJECT_REFERENCE$/assignments/gassign1">HW1</a></li>
  <li><a href="$CANVAS_OBJECT_REFERENCE$/assignments/gquiz1">Quiz 1</a></li>
  <li><a href="$CANVAS_OBJECT_REFERENCE$/assignments/gdisc_assign_1">RE1 Discussion</a></li>
  <li><a href="https://nam02.safelinks.protection.outlook.com/?url=https%3A%2F%2Fdocs.python.org%2F3%2F&amp;data=abc">Python Docs</a></li>
  <li><a href="https://app.datacamp.com/groups/shared_links/SUPERSECRETTOKEN">DataCamp Invite</a></li>
  <li><a href="https://canvas.example.edu/courses/7777/pages/old-page">Stale Cross Course</a></li>
</ul>
<script>alert("xss")</script>
</body></html>""",
    )
    b.add_resource(
        "gwiki_w1", "webcontent", ["wiki_content/week-1-overview.html"], href="wiki_content/week-1-overview.html"
    )

    b.add_file(
        "wiki_content/policies.html",
        """<html><head>
<title>Course Policies</title>
<meta name="identifier" content="gwiki_policies"/>
<meta name="workflow_state" content="active"/>
</head><body><h1>Policies</h1><p>Be kind.</p></body></html>""",
    )
    b.add_resource(
        "gwiki_policies", "webcontent", ["wiki_content/policies.html"], href="wiki_content/policies.html"
    )

    b.add_file(
        "wiki_content/old-draft.html",
        """<html><head>
<title>Old Draft</title>
<meta name="identifier" content="gwiki_unpub"/>
<meta name="workflow_state" content="unpublished"/>
</head><body>
<p><a href="$IMS-CC-FILEBASE$/Old/Legacy.pdf">Legacy</a></p>
</body></html>""",
    )
    b.add_resource(
        "gwiki_unpub", "webcontent", ["wiki_content/old-draft.html"], href="wiki_content/old-draft.html"
    )

    # Assignment referencing duplicate copy of ProjectSpec-1.pdf + starter.zip + rubric
    b.add_file(
        "gassign1/assignment_settings.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<assignment identifier="gassign1" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <title>HW1: Regression</title>
  <due_at>2026-01-15T07:59:59</due_at>
  <assignment_group_identifierref>ggrp_hw</assignment_group_identifierref>
  <rubric_identifierref>grub1</rubric_identifierref>
  <workflow_state>published</workflow_state>
  <points_possible>20.0</points_possible>
  <grading_type>points</grading_type>
  <submission_types>online_text_entry,online_upload</submission_types>
</assignment>""",
    )
    b.add_file(
        "gassign1/hw1-regression.html",
        """<html><head><title>Assignment: HW1</title></head><body>
<h3>Instructions</h3>
<p>Read <a href="$IMS-CC-FILEBASE$/Uploaded%20Media%202/ProjectSpec-1.pdf">Project Spec Copy</a></p>
<p>Starter: <a href="$IMS-CC-FILEBASE$/Uploaded%20Media%202/starter.zip">starter.zip</a></p>
</body></html>""",
    )
    b.add_resource(
        "gassign1",
        "associatedcontent/imscc_xmlv1p1/learning-application-resource",
        ["gassign1/hw1-regression.html", "gassign1/assignment_settings.xml"],
        href="gassign1/hw1-regression.html",
    )

    # Quiz with access_code, available=false, unrewritten same-course link, and non-CC QTI answer key
    b.add_file(
        "gquiz1/assessment_qti.xml",
        """<?xml version="1.0"?>
<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">
  <assessment ident="gquiz1" title="Quiz 1"><section ident="root_section"/></assessment>
</questestinterop>""",
    )
    b.add_file(
        "gquiz1/assessment_meta.xml",
        """<?xml version="1.0"?>
<quiz xmlns="http://canvas.instructure.com/xsd/cccv1p0" identifier="gquiz1">
  <title>Quiz 1</title>
  <description>&lt;p&gt;&lt;a title="Quiz_4.ipynb" href="/courses/9001/files/77777?wrap=1"&gt;Quiz_4.ipynb&lt;/a&gt;&lt;/p&gt;</description>
  <quiz_type>assignment</quiz_type>
  <points_possible>10.0</points_possible>
  <access_code>SECRETQUIZ123</access_code>
  <available>false</available>
  <assignment identifier="abcdef0123456789abcdef0123456789">
    <title>Quiz 1</title>
    <workflow_state>published</workflow_state>
    <assignment_group_identifierref>ggrp_quiz</assignment_group_identifierref>
  </assignment>
</quiz>""",
    )
    b.add_file(
        "non_cc_assessments/gquiz1.xml.qti",
        """<?xml version="1.0"?>
<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">
  <assessment ident="gquiz1" title="Quiz 1">
    <section ident="root_section">
      <item ident="q1" title="Q1">
        <itemmetadata><qtimetadata>
          <qtimetadatafield>
            <fieldlabel>question_type</fieldlabel>
            <fieldentry>multiple_choice_question</fieldentry>
          </qtimetadatafield>
        </qtimetadata></itemmetadata>
        <presentation><material><mattext>What is 2+2?</mattext></material></presentation>
        <resprocessing>
          <respcondition continue="No">
            <conditionvar><varequal respident="r1">CORRECT_ANSWER_SECRET</varequal></conditionvar>
            <setvar action="Set" varname="SCORE">100</setvar>
          </respcondition>
        </resprocessing>
        <itemfeedback ident="fb1"><flow_mat><material><mattext>Secret explanation</mattext></material></flow_mat></itemfeedback>
      </item>
    </section>
  </assessment>
</questestinterop>""",
    )
    b.add_resource(
        "gquiz1",
        "imsqti_xmlv1p2/imscc_xmlv1p1/assessment",
        ["gquiz1/assessment_qti.xml"],
        dependencies=["iquiz1_meta"],
    )
    b.add_resource(
        "iquiz1_meta",
        "associatedcontent/imscc_xmlv1p1/learning-application-resource",
        ["gquiz1/assessment_meta.xml", "non_cc_assessments/gquiz1.xml.qti"],
        href="gquiz1/assessment_meta.xml",
    )

    # Graded discussion (3 distinct IDs) + Announcement
    b.add_file(
        "gdisc_topic_1.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<topic xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imsdt_v1p1">
  <title>RE1 Discussion</title>
  <text texttype="text/html">&lt;p&gt;Discuss overfitting.&lt;/p&gt;</text>
</topic>""",
    )
    b.add_file(
        "gdisc_meta_1.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<topicMeta identifier="gdisc_meta_1" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <topic_id>gdisc_topic_1</topic_id>
  <title>RE1 Discussion</title>
  <type>topic</type>
  <discussion_type>threaded</discussion_type>
  <workflow_state>active</workflow_state>
  <assignment identifier="gdisc_assign_1">
    <title>RE1 Discussion</title>
    <points_possible>10.0</points_possible>
    <assignment_group_identifierref>ggrp_hw</assignment_group_identifierref>
    <rubric_identifierref>grub1</rubric_identifierref>
  </assignment>
</topicMeta>""",
    )
    b.add_resource(
        "gdisc_topic_1",
        "imsdt_xmlv1p1",
        ["gdisc_topic_1.xml"],
        dependencies=["gdisc_meta_1"],
    )
    b.add_resource(
        "gdisc_meta_1",
        "associatedcontent/imscc_xmlv1p1/learning-application-resource",
        ["gdisc_meta_1.xml"],
    )

    b.add_file(
        "gann_topic_1.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<topic xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imsdt_v1p1">
  <title>Welcome Announcement</title>
  <text texttype="text/html">&lt;p&gt;Welcome to class!&lt;/p&gt;</text>
</topic>""",
    )
    b.add_file(
        "gann_meta_1.xml",
        """<?xml version="1.0" encoding="UTF-8"?>
<topicMeta identifier="gann_meta_1" xmlns="http://canvas.instructure.com/xsd/cccv1p0">
  <topic_id>gann_topic_1</topic_id>
  <title>Welcome Announcement</title>
  <type>announcement</type>
  <workflow_state>active</workflow_state>
</topicMeta>""",
    )
    b.add_resource(
        "gann_topic_1",
        "imsdt_xmlv1p1",
        ["gann_topic_1.xml"],
        dependencies=["gann_meta_1"],
    )
    b.add_resource(
        "gann_meta_1",
        "associatedcontent/imscc_xmlv1p1/learning-application-resource",
        ["gann_meta_1.xml"],
    )

    b.org_modules_xml.append(
        """        <item identifier="gmod1">
          <title>Week 1: Foundations</title>
          <item identifier="gitem1" identifierref="gwiki_w1">
            <title>Week 1 Overview</title>
          </item>
        </item>"""
    )

    return b
