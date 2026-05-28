"""Profile → LaTeX → PDF.

The flow:
  1. Load profile.yaml as Pydantic Profile
  2. Render a Jinja2 template (.tex.j2) with profile data → .tex
  3. Compile .tex to PDF (XeLaTeX preferred for fontspec/Google Fonts)

LaTeX-safe Jinja delimiters: << var >>, <% for x in y %>
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.config import settings
from app.db.profile import Profile


LATEX_JINJA_ENV = dict(
    block_start_string="<%",
    block_end_string="%>",
    variable_start_string="<<",
    variable_end_string=">>",
    comment_start_string="<#",
    comment_end_string="#>",
    trim_blocks=True,
    lstrip_blocks=True,
    autoescape=False,
)


# LaTeX special characters that need escaping in user-supplied text.
# Order matters: backslash first.
_LATEX_ESCAPES = [
    ("\\", r"\textbackslash{}"),
    ("&", r"\&"),
    ("%", r"\%"),
    ("$", r"\$"),
    ("#", r"\#"),
    ("_", r"\_"),
    ("{", r"\{"),
    ("}", r"\}"),
    ("~", r"\textasciitilde{}"),
    ("^", r"\textasciicircum{}"),
]


def tex_escape(s) -> str:
    """Escape LaTeX special chars. Available in templates as `| tex`."""
    if s is None:
        return ""
    out = str(s)
    for char, repl in _LATEX_ESCAPES:
        out = out.replace(char, repl)
    return out


def strip_url(url) -> str:
    """Strip scheme + trailing slash for display.
    https://linkedin.com/in/jiawei-long/  ->  linkedin.com/in/jiawei-long
    """
    if not url:
        return ""
    s = str(url)
    for prefix in ("https://", "http://"):
        if s.startswith(prefix):
            s = s[len(prefix):]
            break
    return s.rstrip("/")


def make_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(settings.templates_dir),
        undefined=StrictUndefined,
        **LATEX_JINJA_ENV,
    )
    env.filters["tex"] = tex_escape
    env.filters["strip_url"] = strip_url
    return env


def render_tex(profile: Profile, template_name: str = "dorie_long.tex.j2") -> str:
    """Render LaTeX source from a profile. Returns the .tex content as string."""
    env = make_env()
    template = env.get_template(template_name)
    return template.render(p=profile.model_dump())


def _pick_engine() -> list[str]:
    """Pick the best available LaTeX engine. Returns the command prefix.

    Priority:
      1. xelatex (MacTeX or TeX Live) — best fontspec support
      2. tectonic — single-binary, also supports XeTeX features
      3. lualatex — fallback that handles fontspec
      4. pdflatex — won't work with fontspec, but flagged here for diagnostics
    """
    if shutil.which("xelatex"):
        return ["xelatex", "-interaction=nonstopmode"]
    if shutil.which("tectonic"):
        # tectonic is XeTeX-based by default; supports fontspec
        return ["tectonic", "--keep-logs"]
    if shutil.which("lualatex"):
        return ["lualatex", "-interaction=nonstopmode"]
    if shutil.which("pdflatex"):
        raise RuntimeError(
            "Only pdflatex is available, but this resume template uses fontspec "
            "(EB Garamond / Abel / Adamina), which requires XeLaTeX or LuaLaTeX. "
            "Install MacTeX (`brew install --cask mactex-no-gui`) or tectonic "
            "(`brew install tectonic`)."
        )
    raise RuntimeError(
        "No LaTeX engine found. Install one of:\n"
        "  brew install --cask mactex-no-gui   (large, but most complete)\n"
        "  brew install tectonic                (small, single binary)"
    )


def compile_pdf(tex_path: Path, out_dir: Path | None = None) -> Path:
    """Compile a .tex file to PDF. Returns the path to the produced PDF."""
    out_dir = out_dir or tex_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    engine_cmd = _pick_engine()
    engine_name = engine_cmd[0]

    if engine_name == "tectonic":
        cmd = engine_cmd + ["--outdir", str(out_dir), str(tex_path)]
    else:
        # xelatex/lualatex/pdflatex
        cmd = engine_cmd + [
            "-output-directory", str(out_dir),
            str(tex_path),
        ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    pdf_path = out_dir / (tex_path.stem + ".pdf")
    if result.returncode != 0 or not pdf_path.exists():
        log_tail = (result.stdout or "")[-3000:] + "\n" + (result.stderr or "")[-1500:]
        raise RuntimeError(
            f"LaTeX compilation failed using `{engine_name}`:\n"
            f"{log_tail}\n\n"
            f"Tex file kept at: {tex_path}\n"
            f"If this is a font error, make sure EB Garamond, Abel, and Adamina "
            f"are installed system-wide (Font Book should list them)."
        )
    return pdf_path


def render_master_resume(profile: Profile | None = None,
                          template: str = "dorie_long.tex.j2") -> Path:
    """Render and compile the master resume. Returns PDF path."""
    profile = profile or Profile.from_yaml()
    out_dir = settings.resumes_dir / "master"
    out_dir.mkdir(parents=True, exist_ok=True)

    tex_content = render_tex(profile, template)
    tex_path = out_dir / "master_en.tex"
    tex_path.write_text(tex_content, encoding="utf-8")

    return compile_pdf(tex_path, out_dir)
