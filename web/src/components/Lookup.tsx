// The id input at the top of each tab, with one-click presets.
import { useState } from 'react';

export interface Preset {
  /** What the preset loads (an id, or a special action handled by the tab). */
  value: string;
  label: string;
  /** What the preset shows, in a few words. */
  hint: string;
  /** A planted story from the brief. */
  story?: boolean;
}

interface LookupProps {
  label: string;
  value: string;
  placeholder: string;
  presets: Preset[];
  active: string;
  onLoad(value: string): void;
}

export function Lookup({ label, value, placeholder, presets, active, onLoad }: LookupProps) {
  const [draft, setDraft] = useState(value);
  const [shown, setShown] = useState(value);
  if (shown !== value) {
    // A preset or a link elsewhere changed the id: show it in the box.
    setShown(value);
    setDraft(value);
  }
  return (
    <div className="lookup">
      <form
        className="lookup-form"
        onSubmit={(e) => {
          e.preventDefault();
          const v = draft.trim();
          if (v) onLoad(v);
        }}
      >
        <label>
          <span className="lookup-label">{label}</span>
          <input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={placeholder}
            spellCheck={false}
            autoCapitalize="characters"
            autoComplete="off"
          />
        </label>
        <button type="submit" className="primary">
          Look up
        </button>
      </form>
      <ul className="presets" aria-label="Examples">
        {presets.map((p) => (
          <li key={p.value}>
            <button
              type="button"
              className={`preset${active === p.value ? ' active' : ''}${p.story ? ' story' : ''}`}
              aria-pressed={active === p.value}
              onClick={() => onLoad(p.value)}
            >
              <span className="preset-label">{p.label}</span>
              <span className="preset-hint">{p.hint}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
