import { useEffect, useState } from "react";

type Source = { doc: string; score: number; text: string };
type DocInfo = { doc_title: string; passages: number };

const API =
  import.meta.env.VITE_API_URL ??
  (import.meta.env.DEV ? "http://localhost:8000/api" : "/api");

const DESCRIPTION =
  "Pit Wall is a fan-facing Formula 1 regulations explainer built on " +
  "retrieval-augmented generation over the complete official 2027 FIA " +
  "Formula 1 Regulations, all six sections. Ask a question and get an answer " +
  "whose claims cite the source passages used to generate them. When the " +
  "regulations don't cover a question, it says so instead of guessing.";

const STACK = ["Python", "FastAPI", "React", "TypeScript", "PostgreSQL", "pgvector", "Cohere"];

const EXAMPLES = [
  "When can lapped cars unlap themselves under the safety car?",
  "What happens if a team breaks parc fermé?",
  "How are time penalties served at a pit stop?",
  "What is the two compound tyre rule?",
  "What does the cost cap cover?",
  "What are the power unit allocation limits?",
];

const DOC_NAMES: Record<string, string> = {
  reg_fia2027_section_a_general: "FIA 2027 Regulations — Section A (General Provisions)",
  reg_fia2027_section_b_sporting: "FIA 2027 Regulations — Section B (Sporting)",
  reg_fia2027_section_c_technical: "FIA 2027 Regulations — Section C (Technical)",
  reg_fia2027_section_d_financial_teams: "FIA 2027 Regulations — Section D (Financial, Teams)",
  reg_fia2027_section_e_financial_pu: "FIA 2027 Regulations — Section E (Financial, PU Manufacturers)",
  reg_fia2027_section_f_operational: "FIA 2027 Regulations — Section F (Operational)",
};

function docName(title: string): string {
  return DOC_NAMES[title] ?? title;
}

function initialDark(): boolean {
  const saved = localStorage.getItem("theme");
  return saved === "dark" || (!saved && window.matchMedia("(prefers-color-scheme: dark)").matches);
}

export default function App() {
  const [docs, setDocs] = useState<DocInfo[]>([]);
  const [docsLoaded, setDocsLoaded] = useState(false);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [sources, setSources] = useState<Source[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [isDark, setIsDark] = useState(initialDark);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", isDark ? "dark" : "light");
    localStorage.setItem("theme", isDark ? "dark" : "light");
  }, [isDark]);

  useEffect(() => {
    fetch(`${API}/documents`)
      .then(async (r) => {
        if (!r.ok) throw new Error(`API returned ${r.status}`);
        return r.json();
      })
      .then((d) => setDocs(d.documents ?? []))
      .catch(() =>
        setError(
          import.meta.env.DEV
            ? "Could not reach the API. Start Docker Compose, then refresh this page."
            : "Could not reach the API. Please try again in a moment.",
        ),
      )
      .finally(() => setDocsLoaded(true));
  }, []);

  async function ask(text: string) {
    const q = text.trim();
    if (!q || busy) return;
    setBusy(true);
    setError("");
    try {
      const r = await fetch(`${API}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      });
      if (r.status === 429) throw new Error("rate limited");
      if (!r.ok) throw new Error(`API returned ${r.status}`);
      const d = await r.json();
      setAnswer(d.answer);
      setSources(d.sources ?? []);
    } catch (e) {
      setAnswer("");
      setSources([]);
      setError(
        e instanceof Error && e.message === "rate limited"
          ? "That is a lot of questions in a short window. Please wait a bit and try again."
          : "The question could not be answered. Please try again in a moment.",
      );
    } finally {
      setBusy(false);
    }
  }


  return (
    <>
      <header className="nav">
        <div className="nav-inner">
          <a className="nav-name" href="/" aria-label="Pit Wall home">
            <img className="nav-logo" src="/pit-wall.svg" alt="" width={28} height={28} />
            Pit Wall
          </a>
          <div className="nav-controls">
            <a className="nav-link" href="https://moonisahmed.com">
              moonisahmed.com
            </a>
            <button
              className="theme-toggle"
              onClick={() => setIsDark((v) => !v)}
              aria-label={isDark ? "Switch to light theme" : "Switch to dark theme"}
            >
              {isDark ? (
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                  <circle cx="12" cy="12" r="4" />
                  <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
                </svg>
              ) : (
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
                </svg>
              )}
            </button>
          </div>
        </div>
      </header>

      <main className="main">
        <section className="hero">
          <p className="eyebrow">Portfolio project</p>
          <h1>Pit Wall</h1>
          <p className="hero-desc">{DESCRIPTION}</p>
          <ul className="tag-list" aria-label="Technologies used">
            {STACK.map((tech) => (
              <li key={tech} className="tag">
                {tech}
              </li>
            ))}
          </ul>
        </section>

        <section className="section" aria-labelledby="ask-label">
          <h2 className="section-label" id="ask-label">
            Ask Pit Wall
          </h2>
          <p className="mode-blurb">
            All six sections of the official 2027 FIA Formula 1 Regulations: General, Sporting,
            Technical, Financial, and Operational.
          </p>
          <div className="ask-card">
            <label className="sr-only" htmlFor="question">
              Your question
            </label>
            <textarea
              id="question"
              className="ask-input"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) ask(question);
              }}
              rows={3}
              maxLength={500}
              placeholder="Ask about the 2027 FIA regulations…"
            />
            <div className="ask-actions">
              <span className="ask-hint">Answers cite their source passages, or say “I don’t know”.</span>
              <button className="btn btn-primary" onClick={() => ask(question)} disabled={busy || !question.trim()}>
                {busy ? "Thinking…" : "Ask"}
              </button>
            </div>
          </div>
          <div className="examples" aria-label="Example questions">
            {EXAMPLES.map((example) => (
              <button
                key={example}
                className="example-chip"
                disabled={busy}
                onClick={() => {
                  setQuestion(example);
                  ask(example);
                }}
              >
                {example}
              </button>
            ))}
          </div>

          {error && (
            <p className="alert" role="alert">
              {error}
            </p>
          )}

          {answer && (
            <div style={{ marginTop: "2rem" }}>
              <h3 className="section-label">Answer</h3>
              <article className="answer-card" aria-live="polite">
                <p className="answer-text">{answer}</p>
                <h4 className="sources-label">Sources</h4>
                {sources.length === 0 ? (
                  <p className="no-sources">
                    No passage in the regulations covered that question, so nothing was cited.
                  </p>
                ) : (
                  sources.map((s, i) => (
                    <div className="source-card" key={i}>
                      <div className="source-header">
                        <span className="source-doc">{docName(s.doc)}</span>
                        <span className="source-score">similarity {s.score.toFixed(2)}</span>
                      </div>
                      <p className="source-text">{s.text}</p>
                    </div>
                  ))
                )}
              </article>
            </div>
          )}
        </section>

        <section className="section" aria-labelledby="docs-label">
          <h2 className="section-label" id="docs-label">
            Indexed documents
          </h2>
          {docs.length > 0 ? (
            <ul className="doc-list">
              {docs.map((d) => (
                <li className="doc-card" key={d.doc_title}>
                  <span className="doc-title">{docName(d.doc_title)}</span>
                  <span className="doc-meta">
                    {d.passages} {d.passages === 1 ? "passage" : "passages"}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="docs-empty">
              {docsLoaded ? "The regulations are not indexed yet." : "Loading documents…"}
            </p>
          )}
        </section>
      </main>

      <footer className="footer">
        <div className="footer-content">
          <span>
            Built by <a href="https://moonisahmed.com">Moonis Ahmed</a> · Unofficial fan demo, not
            affiliated with the FIA or Formula 1
          </span>
          <span>
            Regulations via <a href="https://www.fia.com/regulation/category/110">fia.com</a> ·
            Cohere Embed + Command
          </span>
        </div>
      </footer>
    </>
  );
}
