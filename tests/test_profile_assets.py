import sys
import tempfile
import unittest
from html.parser import HTMLParser
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_profile_assets import (
    collect_local_references,
    find_images_without_alt,
    find_invalid_svg_references,
    find_missing_references,
    find_raster_asset_budget_violations,
)


class PictureSourceCollector(HTMLParser):
    """Collect source and image elements inside README picture elements."""

    def __init__(self):
        super().__init__()
        self.pictures = []
        self.current_picture = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "picture":
            self.current_picture = {"sources": [], "images": []}
        elif self.current_picture is not None and tag == "source":
            self.current_picture["sources"].append(attributes)
        elif self.current_picture is not None and tag == "img":
            self.current_picture["images"].append(attributes)

    def handle_endtag(self, tag):
        if tag == "picture" and self.current_picture is not None:
            self.pictures.append(self.current_picture)
            self.current_picture = None


class ProfileAssetCheckerTests(unittest.TestCase):
    def test_collects_html_and_markdown_local_references(self):
        readme = """
[Guide](docs/guide.md "Read the guide")
![Diagram](assets/my%20diagram.svg)
[Space path](<docs/guide with spaces.md>)
<a href="./M.%20Saad%20Nazir.pdf">Résumé</a>
<a href="https://example.com">External HTML</a>
[External Markdown](https://example.com)
[Section](#about)
"""
        self.assertEqual(
            {
                "docs/guide.md",
                "assets/my diagram.svg",
                "docs/guide with spaces.md",
                "./M. Saad Nazir.pdf",
            },
            collect_local_references(readme),
        )

    def test_collects_picture_srcset_candidates(self):
        readme = """
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/header-dark.svg" />
  <source srcset="assets/wide.svg 2x, https://example.com/remote.svg 1x" />
  <source srcset="data:image/svg+xml,%3Csvg%3E 1x, assets/chart,final.svg 2x" />
  <source srcset="assets/first.svg, assets/second.svg" />
  <img src="assets/header-light.svg" alt="Header" />
</picture>
"""
        self.assertEqual(
            {"assets/header-dark.svg", "assets/wide.svg", "assets/chart,final.svg", "assets/first.svg", "assets/second.svg", "assets/header-light.svg"},
            collect_local_references(readme),
        )

    def test_collects_destinations_with_balanced_and_escaped_parentheses(self):
        readme = r"""
[Chart](assets/chart_(v2).svg)
![Escaped chart](assets/chart_\(v3\).svg)
[Spaced chart](<assets/chart (final).svg>)
"""
        self.assertEqual(
            {
                "assets/chart_(v2).svg",
                "assets/chart_(v3).svg",
                "assets/chart (final).svg",
            },
            collect_local_references(readme),
        )

    def test_ignores_fenced_and_inline_code_examples(self):
        readme = """
```markdown
[Fake link](missing-fenced.md)
[Fake reference]: missing-fenced-reference.md
[Fake reference]
[Fake multiline]:
  missing-fenced-multiline.md
[Fake multiline]
<a href="missing-fenced.html">Fake HTML</a>
```

~~~html
<img src="missing-image.svg" />
~~~

Inline example: `[not a link](missing-inline.md)`.

[Real link](docs/real.md)
"""
        self.assertEqual({"docs/real.md"}, collect_local_references(readme))

    def test_ignores_image_alt_errors_inside_html_comments(self):
        readme = """<!--
<img src="hidden.svg">
-->
<img src="visible.svg">
"""
        self.assertEqual([4], find_images_without_alt(readme))

    def test_removes_html_comments_before_processing_code_fences(self):
        readme = """<!--
```
-->
[Real link](docs/real.md)
<img src="real.svg" alt="Real image">
"""
        self.assertEqual(
            {"docs/real.md", "real.svg"},
            collect_local_references(readme),
        )
        self.assertEqual([], find_images_without_alt(readme))

    def test_ignores_html_comment_markers_inside_inline_code(self):
        readme = """Inline: `<!--` example.
[Real link](docs/real.md)
<img src="real.svg" alt="Real image">
"""
        self.assertEqual(
            {"docs/real.md", "real.svg"},
            collect_local_references(readme),
        )
        self.assertEqual([], find_images_without_alt(readme))

    def test_ignores_html_comment_markers_inside_fenced_code(self):
        readme = """```html
<!-- not a real comment
```
[Real link](docs/real.md)
<img src="real.svg" alt="Real image">
"""
        self.assertEqual(
            {"docs/real.md", "real.svg"},
            collect_local_references(readme),
        )
        self.assertEqual([], find_images_without_alt(readme))

    def test_ignores_html_comment_markers_inside_indented_code(self):
        readme = """Example:

    <!-- not a real comment

[Real link](docs/real.md)
<img src="real.svg" alt="Real image">
"""
        self.assertEqual(
            {"docs/real.md", "real.svg"},
            collect_local_references(readme),
        )
        self.assertEqual([], find_images_without_alt(readme))

    def test_ignores_html_comment_markers_inside_multiline_inline_code(self):
        readme = """Inline: `code
<!-- still code
end`
[Real link](docs/real.md)
<img src="real.svg" alt="Real image">
"""
        self.assertEqual(
            {"docs/real.md", "real.svg"},
            collect_local_references(readme),
        )
        self.assertEqual([], find_images_without_alt(readme))

    def test_ignores_markdown_destinations_inside_html_comments(self):
        readme = """<!--
[Old guide](missing-guide.md)
[Old reference]: missing-reference.md
[Old reference]
![Old image](missing-image.svg)
-->
[Current guide](docs/current.md)
"""
        self.assertEqual(
            {"docs/current.md"},
            collect_local_references(readme),
        )

    def test_ignores_markdown_destinations_inside_unclosed_html_comments(self):
        readme = """[Current guide](docs/current.md)

<!--
[Hidden guide](missing-guide.md)
"""
        self.assertEqual(
            {"docs/current.md"},
            collect_local_references(readme),
        )

    def test_ignores_fenced_code_examples_inside_blockquotes(self):
        readme = """
> Quoted example:
> ```html
> <img src="missing-image.svg">
> [Fake link](missing-link.md)
> ```
>
> Nested quote:
> > ~~~html
> > <img src="nested-missing.svg">
> > ~~~
>
[Real link](docs/real.md)
<img src="real-image.svg" alt="Real image">
"""
        self.assertEqual(
            {"docs/real.md", "real-image.svg"},
            collect_local_references(readme),
        )
        self.assertEqual([], find_images_without_alt(readme))

    def test_ignores_indented_code_examples(self):
        readme = """
Example:

    [Fake link](missing.md)
    <img src="missing.svg">

Real content:
[Real link](docs/real.md)
<img src="real.svg" alt="Real image">
"""
        self.assertEqual(
            {"docs/real.md", "real.svg"},
            collect_local_references(readme),
        )
        self.assertEqual([], find_images_without_alt(readme))

    def test_ignores_indented_code_inside_nested_blockquotes(self):
        readme = """> Quoted example:
>
>     [Fake link](missing.md)
>     <img src="missing.svg">
>
> > Nested quote:
> >
> >     <img src="nested.svg">
>
[Real link](docs/real.md)
<img src="real.svg" alt="Real image">
"""
        self.assertEqual(
            {"docs/real.md", "real.svg"},
            collect_local_references(readme),
        )
        self.assertEqual([], find_images_without_alt(readme))

    def test_does_not_treat_indented_paragraph_continuations_as_code(self):
        readme = """Paragraph starts here
    [Still a paragraph link](docs/indented.md)
"""
        self.assertEqual(
            {"docs/indented.md"},
            collect_local_references(readme),
        )

    def test_collects_nested_bracket_labels_and_images(self):
        readme = r"""
[Read [the guide] carefully](docs/guide.md)
![Preview [dark mode]](assets/preview.svg)
[Escaped \[label\]](docs/escaped-label.md)
"""
        self.assertEqual(
            {
                "docs/guide.md",
                "assets/preview.svg",
                "docs/escaped-label.md",
            },
            collect_local_references(readme),
        )

    def test_collects_full_collapsed_and_shortcut_reference_links(self):
        readme = """
[Guide]: docs/guide.md "Guide title"
[Badge]: <assets/badge (blue).svg>
[guide text][Guide]
[Guide][]
[Guide]
![status][Badge]
[Missing reference][not-defined]
"""
        self.assertEqual(
            {"docs/guide.md", "assets/badge (blue).svg"},
            collect_local_references(readme),
        )

    def test_reference_labels_ignore_case_and_collapse_whitespace(self):
        readme = """
[API   Guide]: docs/api.md
[Read the API guide][ api guide ]
"""
        self.assertEqual({"docs/api.md"}, collect_local_references(readme))

    def test_collects_multiline_reference_definitions(self):
        readme = """
[API Guide]:
    docs/api.md
    "API reference"

[Project
  Guide]: <assets/project guide.svg>
[API Guide]
[Project Guide]

[Long title]: docs/long-title.md
  "A title that
  spans multiple lines"
[Long title]
"""
        self.assertEqual(
            {
                "docs/api.md",
                "assets/project guide.svg",
                "docs/long-title.md",
            },
            collect_local_references(readme),
        )

    def test_rejects_reference_definition_with_blank_line_before_destination(self):
        readme = """
[Broken]:

  missing.md
[Broken]
"""
        self.assertEqual(set(), collect_local_references(readme))

    def test_reports_image_elements_without_alt_attributes(self):
        readme = """
<picture>
  <img src="hero.svg" alt="Profile summary">
  <img src="diagram.svg">
  <img src="decorative-divider.svg" alt="">
</picture>
"""
        self.assertEqual([4], find_images_without_alt(readme))

    def test_ignores_image_examples_in_fenced_and_inline_code(self):
        readme = """
```html
<img src="fenced.svg">
```

Inline example: `<img src="inline.svg">`.

<img src="real.svg" alt="A real image">
"""
        self.assertEqual([], find_images_without_alt(readme))

    def test_reports_missing_and_escaping_paths_but_accepts_existing_files(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            (root / "assets").mkdir()
            (root / "assets" / "logo.svg").write_text("svg", encoding="utf-8")

            self.assertEqual(
                ["../outside.md (path escapes repository)", "missing.md"],
                find_missing_references(
                    root,
                    {"assets/logo.svg", "missing.md", "../outside.md"},
                ),
            )

    def test_validates_referenced_svg_documents(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            assets = root / "assets"
            assets.mkdir()
            (assets / "valid.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg"><title>Valid</title></svg>',
                encoding="utf-8",
            )
            (assets / "broken.svg").write_text(
                "<svg><path></svg>",
                encoding="utf-8",
            )
            (assets / "wrong-root.svg").write_text("<html/>", encoding="utf-8")
            (assets / "missing-namespace.svg").write_text(
                "<svg><title>Missing namespace</title></svg>",
                encoding="utf-8",
            )
            (assets / "wrong-namespace.svg").write_text(
                '<svg xmlns="https://example.com/not-svg"><title>Wrong namespace</title></svg>',
                encoding="utf-8",
            )
            (assets / "unused.svg").write_text("<svg>", encoding="utf-8")
            (assets / "directory.svg").mkdir()

            violations = find_invalid_svg_references(
                root,
                {
                    "assets/valid.svg",
                    "assets/broken.svg",
                    "assets/wrong-root.svg",
                    "assets/missing-namespace.svg",
                    "assets/wrong-namespace.svg",
                    "assets/directory.svg",
                    "assets/missing.svg",
                    "notes.md",
                },
            )

            self.assertEqual(5, len(violations))
            self.assertTrue(
                violations[0].startswith(
                    "assets/broken.svg (invalid SVG XML:"
                )
            )
            self.assertEqual(
                "assets/directory.svg (not a regular file)",
                violations[1],
            )
            self.assertEqual(
                "assets/missing-namespace.svg (root element is not a namespaced SVG <svg>)",
                violations[2],
            )
            self.assertEqual(
                "assets/wrong-namespace.svg (root element is not a namespaced SVG <svg>)",
                violations[3],
            )
            self.assertEqual(
                "assets/wrong-root.svg (root element is not a namespaced SVG <svg>)",
                violations[4],
            )

    def test_enforces_per_file_and_aggregate_raster_asset_budgets(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            assets = root / "assets"
            assets.mkdir()
            (assets / "large.webp").write_bytes(b"x" * 101)
            (assets / "small.gif").write_bytes(b"x" * 60)
            (assets / "vector.svg").write_bytes(b"x" * 1000)

            self.assertEqual(
                [
                    "assets/large.webp (101 bytes; per-file limit 100 bytes)",
                    "Raster assets total 161 bytes; aggregate limit 150 bytes",
                ],
                find_raster_asset_budget_violations(
                    root,
                    max_file_bytes=100,
                    max_total_bytes=150,
                ),
            )

    def test_current_raster_assets_fit_the_size_budget(self):
        repository_root = Path(__file__).resolve().parents[1]
        self.assertEqual([], find_raster_asset_budget_violations(repository_root))

    def test_root_relative_path_is_resolved_inside_repository(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            (root / "logo.svg").write_text("svg", encoding="utf-8")
            self.assertEqual([], find_missing_references(root, {"/logo.svg"}))

    def test_animated_project_previews_have_reduced_motion_fallbacks(self):
        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(
            encoding="utf-8"
        )
        parser = PictureSourceCollector()
        parser.feed(readme)

        expected = {
            "assets/now/ucp-gate-vision.gif": {
                (
                    "(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)",
                    "assets/now-gate-vision-dark.svg",
                ),
                (
                    "(prefers-reduced-motion: reduce)",
                    "assets/now-gate-vision-light.svg",
                ),
            },
            "assets/now/agrivision.webp": {
                (
                    "(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)",
                    "assets/now-agrivision-dark.svg",
                ),
                (
                    "(prefers-reduced-motion: reduce)",
                    "assets/now-agrivision-light.svg",
                ),
            },
        }
        found = set()

        for picture in parser.pictures:
            sources = {
                (source.get("media"), source.get("srcset"))
                for source in picture["sources"]
            }
            for image in picture["images"]:
                animated_source = image.get("src")
                if animated_source not in expected:
                    continue
                self.assertTrue(
                    expected[animated_source].issubset(sources),
                    f"{animated_source} needs light and dark reduced-motion fallbacks",
                )
                found.add(animated_source)

        self.assertEqual(set(expected), found)


    def test_button_image_alt_text_matches_generated_svg_titles(self):
        repository_root = Path(__file__).resolve().parents[1]
        readme = (repository_root / "README.md").read_text(encoding="utf-8")
        parser = PictureSourceCollector()
        parser.feed(readme)

        svg_namespace = "{http://www.w3.org/2000/svg}"
        checked_buttons = set()

        for picture in parser.pictures:
            dark_sources = {
                source.get("srcset") for source in picture["sources"]
            }
            for image in picture["images"]:
                light_source = image.get("src", "")
                if not (
                    light_source.startswith("assets/btn-")
                    and light_source.endswith("-light.svg")
                ):
                    continue

                dark_source = light_source.replace("-light.svg", "-dark.svg")
                self.assertIn(
                    dark_source,
                    dark_sources,
                    f"{light_source} needs a matching dark-mode source",
                )

                labels = []
                for source in (light_source, dark_source):
                    svg_path = repository_root / source
                    self.assertTrue(svg_path.is_file(), f"Missing {source}")
                    svg_root = ET.parse(svg_path).getroot()
                    title = svg_root.find(f"{svg_namespace}title")
                    self.assertIsNotNone(title, f"{source} has no SVG title")
                    label = "".join(title.itertext()).strip() if title is not None else ""
                    self.assertTrue(label, f"{source} has an empty SVG title")
                    labels.append(label)

                self.assertEqual(
                    labels[0],
                    labels[1],
                    f"{light_source} and {dark_source} have different labels",
                )
                self.assertEqual(
                    labels[0],
                    image.get("alt"),
                    f"{light_source} README alt text does not match its SVG title",
                )
                checked_buttons.add(light_source)

        self.assertGreater(
            len(checked_buttons),
            0,
            "Expected to validate at least one generated button image",
        )


if __name__ == "__main__":
    unittest.main()
