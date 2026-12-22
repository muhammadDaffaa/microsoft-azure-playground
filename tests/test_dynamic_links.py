from pathlib import Path

HTML = (Path(__file__).parents[1] / "app/static/index.html").read_text()


def test_links_are_preserved_curved_and_drawn_progressively():
    assert "const linkState=new Map()" in HTML
    assert 'document.createElementNS(ns,"path")' in HTML
    assert "@keyframes linkDraw" in HTML
    assert "@keyframes linkRetract" in HTML
    assert "function springLinks()" in HTML
    assert 'svg.innerHTML=edges.map' not in HTML


def test_link_mode_has_rubber_band_preview_before_connecting():
    assert 'id="linkPreview"' in HTML or 'preview.id="linkPreview"' in HTML
    assert "linkPointer" in HTML
    assert "function connectNodes(a,b)" in HTML


def test_adding_node_preserves_manual_links():
    assert "function connectNewNode(n)" in HTML
    assert "nodes.push(n);layout();connectNewNode(n)" in HTML
    assert "nodes.push(n);autoEdges()" not in HTML


def test_dynamic_links_respect_reduced_motion():
    assert "@media(prefers-reduced-motion:reduce)" in HTML
    assert "reducedMotion()" in HTML
