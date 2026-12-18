import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reply_markdown import reply_html_to_markdown

YAML = "- name: Demo\n  hosts: all\n"
# Structure captured from a live Gemini reply: tree view + hidden copy + formatted copy.
YAML_BLOCK = f"""
<response-element><code-block><div class="code-block">
<json-yaml-tree-view><code-block-header-shell><div class="header-bar">
<span class="type-label"> YAML </span><gem-segmented-button-row>Tree Code</gem-segmented-button-row>
</div></code-block-header-shell><div>0:<button>Copy path</button>name: Demo<span class="collapsed-summary-chip">2 keys</span></div></json-yaml-tree-view>
<pre class="only-show-to-message-actions"><code>{YAML}</code></pre>
<pre><code class="code-container formatted language-yaml">{YAML}</code></pre>
</div></code-block></response-element>"""
BASH_BLOCK = """<code-block><div class="code-block"><div class="decoration"><span>Bash</span>
<gem-icon-button class="copy-button"></gem-icon-button></div>
<pre><code class="code-container formatted language-shell">ansible-playbook site.yml
</code></pre></div></code-block>"""


class ReplyMarkdownChecks(unittest.TestCase):
    def test_viewer_widget_is_removed_and_code_emitted_once(self):
        out = reply_html_to_markdown("<p>Intro</p>" + YAML_BLOCK)
        self.assertEqual(out.count("hosts: all"), 1)
        for junk in ("Copy path", "Tree", "keys"):
            self.assertNotIn(junk, out)
        self.assertIn("```yaml\n" + YAML.rstrip("\n"), out)

    def test_language_label_is_not_leaked_and_fence_is_tagged(self):
        out = reply_html_to_markdown(BASH_BLOCK)
        self.assertEqual(out, "```bash\nansible-playbook site.yml\n```")

    def test_label_used_when_code_has_no_language_class(self):
        html = '<code-block><span class="type-label">Python</span><pre><code>print(1)</code></pre></code-block>'
        self.assertEqual(reply_html_to_markdown(html), "```python\nprint(1)\n```")

    def test_source_chip_removed_but_citation_links_kept(self):
        html = ('<p>Use dnf <source-inline-chip>SSD Nodes</source-inline-chip></p>'
                '<response-element><link-block><a href="https://example.com/x">Doc</a></link-block></response-element>')
        out = reply_html_to_markdown(html)
        self.assertNotIn("SSD Nodes", out)
        self.assertIn("[Doc](https://example.com/x)", out)

    def test_plain_markdown_and_code_without_widget_unchanged(self):
        html = "<h3>Title</h3><p>Use <code>dnf</code>.</p><pre><code class=\"language-sh\">ls\n</code></pre>"
        out = reply_html_to_markdown(html)
        self.assertIn("### Title", out)
        self.assertIn("`dnf`", out)
        self.assertIn("```sh\nls\n```", out)


if __name__ == "__main__":
    unittest.main()
