"""Public reproduction check for sphinx-doc/sphinx issue
"searchindex.js: parallel HTML builds may produce non-deterministic index".

Every assertion below is grounded in the issue text quoted in the comments.
"""
import io

from sphinx.search import IndexBuilder, js_index

DOCS = {
    'conf.py': '',
    'index.rst': 'Index\n=====\n\n.. toctree::\n\n   alpha\n   beta\n   gamma\n',
    'alpha.rst': 'Alpha\n=====\n\nShared heading\n--------------\n\nalpha text\n',
    'beta.rst': 'Beta\n====\n\nShared heading\n--------------\n\nbeta text\n',
    'gamma.rst': 'Gamma\n=====\n\nShared heading\n--------------\n\ngamma text\n',
}
DOCNAMES = ['alpha', 'beta', 'gamma', 'index']


def _searchindex_js(make_app, srcdir, feed_order):
    # A fresh project/environment for every feed order.
    srcdir.mkdir()
    for name, content in DOCS.items():
        (srcdir / name).write_text(content, encoding='utf-8')
    app = make_app('dummy', srcdir=srcdir)
    app.build()
    indexer = IndexBuilder(app.env, app.config.html_search_language or app.config.language,
                           app.config.html_search_options, app.config.html_search_scorer)
    # Issue: "the timing of calls to `index_page` (that in turn calls
    # `IndexBuilder.feed` and importantly populates `IndexBuilder._alltitles`)
    # is unpredictable" -- emulate that by feeding the documents in a given order.
    for docname in feed_order:
        doctree = app.env.get_and_resolve_doctree(docname, app.builder)
        indexer.feed(docname, docname + '.rst', app.env.titles[docname].astext(), doctree)
    # Issue: "... is then reflected in the serialized `searchindex.js` file contents."
    out = io.StringIO()
    indexer.dump(out, js_index)
    return out.getvalue()


def test_searchindex_independent_of_feed_order(make_app, tmp_path):
    forward = _searchindex_js(make_app, tmp_path / 'forward', DOCNAMES)
    backward = _searchindex_js(make_app, tmp_path / 'backward', DOCNAMES[::-1])
    rotated = _searchindex_js(make_app, tmp_path / 'rotated', DOCNAMES[2:] + DOCNAMES[:2])

    # Sanity: the shared section title is present in the serialized index.
    assert 'Shared heading' in forward
    # Issue: "For reproducible results, this is undesirable behaviour." --
    # the serialized searchindex.js must not depend on the order in which
    # documents were fed to the index.
    assert backward == forward
    assert rotated == forward
