from . import lines

BANK = {
    "tools": ["Git", "Figma", "Chrome DevTools", "Storybook", "Playwright", "Lighthouse", "ESLint", "Vercel", "Zustand", "React Query"],
    "summaries": lines("""
        Frontend developer who cares about the person on a three year old phone with a weak signal.
        I build React interfaces in TypeScript and enjoy turning a messy form into three calm steps.
        UI engineer with a design eye, happiest sitting next to the designer and arguing about spacing.
        Web developer focused on accessibility and on components other people can reuse without reading the source.
        Junior frontend developer, self taught first and then ITI, looking for a team that reviews code properly.
        Frontend engineer who measures before optimising and keeps the bundle small on purpose.
    """),
    "senior": lines("""
        Rebuilt the {product} checkout in React, lifting completion on mobile from 61 to 74 percent.
        Brought the largest {product} bundle from 1.8 MB to 420 KB with route splitting and by dropping two date libraries.
        Built a component library of 34 parts in Storybook that three squads now ship with.
        Made the {product} dashboard fully keyboard navigable after a client's accessibility audit.
        Added Arabic support with right to left layout across 50 screens without forking the styles.
        Virtualised the transactions table so 20,000 rows scroll smoothly on a mid range laptop.
        Replaced scattered fetch calls with React Query, which removed most stale data bugs in {product}.
        Set up Playwright for the five journeys that used to be checked by hand before each release.
        Paired with design to define spacing and colour tokens so the {product} app stopped drifting.
        Guided an intern through building the settings area and reviewed every pull request with them.
        Moved the build from Webpack to Vite, taking local reload from 9 seconds to under one.
        Introduced error boundaries and Sentry, which surfaced a crash on old Android that nobody had reported.
        Reworked the onboarding wizard so a half finished form survives a refresh or a dropped connection.
        Cut largest contentful paint on the {product} landing page from 4.1 s to 1.7 s on a 3G profile.
    """),
    "junior": lines("""
        Converted 12 designs from Figma into responsive {product} pages.
        Fixed layout bugs that only showed on Safari and on small Samsung screens.
        Built the profile edit form with validation messages in both Arabic and English.
        Added loading and empty states to {product} screens that used to show a blank page.
        Wrote Jest tests for the price formatting helpers after a rounding bug reached a customer.
        Turned a jQuery image gallery into a small React component.
        Worked with the backend developer to agree response shapes before building the {product} table.
        Improved alt text and colour contrast on the public pages following a Lighthouse report.
        Implemented dark mode with CSS variables, and learned why you test charts in both themes.
        Built email templates that render correctly in Outlook, which took longer than expected.
        Added a debounce to {product} search so it stopped sending a request on every keystroke.
        Maintained the marketing site and published campaign pages within a day or two of the brief.
    """),
    "projects": [
        ("recipe box", "An offline friendly recipe app with search that works without a connection."),
        ("prayer-times widget", "A small embeddable widget with city selection, used on two community sites."),
        ("kanban practice", "Drag and drop board written twice, the second time with proper keyboard support."),
        ("Nile water levels", "A chart page over public readings, built to learn D3 and then rewritten in SVG by hand."),
        ("portfolio v3", "My own site, kept under 60 KB as a personal rule."),
        ("split the bill", "A tiny app for friends to divide a restaurant bill including service and tax."),
    ],
    "grad": lines("""
        A sign language learning web app with webcam practice screens.
        An online exam interface with autosave, tested with sixty classmates.
        A museum guide web app that loads room by room on visitors' phones.
        A volunteering portal for student activities with role based screens.
        A second hand book marketplace for the faculty, with chat between students.
    """),
    "certs": ["Meta Front-End Developer", "ITI Frontend Track", "freeCodeCamp Responsive Web Design", "Deque Web Accessibility", "Udacity React Nanodegree"],
    "repos": [
        ("merchant-reports-ui", "Settlement reports for small shops", "TypeScript"),
        ("form-kit", "Accessible multi step form parts", "TypeScript"),
        ("recipe-box", "Offline recipe search", "TypeScript"),
        ("rtl-playground", "Notes on right to left layouts", "CSS"),
        ("kanban-practice", "Keyboard friendly board", "JavaScript"),
        ("dotfolio", "Personal site", "Astro"),
        ("bill-split", "Divide a bill with friends", "Vue"),
    ],
    "live": [
        ("A button does nothing on one user's phone. How do you find out why?",
         "I would ask them to use another phone, mine works fine.",
         "I would ask for the browser version and try to reproduce it, then read the console errors.",
         "I would check error reports for that browser, reproduce on a real device or emulator, and confirm whether a script failed to load or a feature is unsupported."),
        ("Where would you keep the state of a filtered, paginated table?",
         "In a global variable so every component can reach it.",
         "In component state, or a store if other parts of the page need it.",
         "Filters and page in the url so it can be shared and survives refresh, server data in a query cache, and only the rest in local state."),
        ("Explain to a shop owner why the report looks different today.",
         "It is just the new update, you will get used to it.",
         "We changed how the totals are grouped, the numbers themselves are the same.",
         "Totals are now grouped by payout day instead of sale day; your money is unchanged, and I can show both views side by side for one week."),
        ("You inherit a screen nobody understands. What now?",
         "I would rewrite it from the beginning.",
         "I would read it and add comments while fixing what I was asked to fix.",
         "I would cover its current behaviour with a few end to end tests first, then change it in small steps with the team informed."),
    ],
    "wrong": lines("""
        React is always fast because of the virtual DOM, so the problem must be the server.
        I would wrap every component in useMemo and then it cannot be slow.
        Phones today are powerful so ten thousand rows are not a problem.
        A div with an onClick is exactly the same as a button.
        CSS does not affect performance, only JavaScript does.
    """),
    "good_files": {
        "src/components/AmountField.tsx": '''import { useId, useState } from "react";
import { parseAmount } from "../lib/money";

type Props = { label: string; onChange: (piastres: number | null) => void };

export function AmountField({ label, onChange }: Props) {
  const id = useId();
  const [error, setError] = useState<string>();

  function handle(text: string) {
    const value = parseAmount(text);
    setError(value === null && text ? "Enter a number, for example 120.50" : undefined);
    onChange(value);
  }

  return (
    <div>
      <label htmlFor={id}>{label}</label>
      <input id={id} inputMode="decimal" aria-invalid={!!error} aria-describedby={`${id}-error`}
             onChange={(event) => handle(event.target.value)} />
      <p id={`${id}-error`} role="alert">{error}</p>
    </div>
  );
}
''',
        "src/lib/money.test.ts": '''import { describe, expect, it } from "vitest";
import { parseAmount } from "./money";

describe("parseAmount", () => {
  it("keeps piastres exact", () => expect(parseAmount("0.10")).toBe(10));
  it("accepts arabic digits", () => expect(parseAmount("\\u0661\\u0662")).toBe(1200));
  it("rejects words", () => expect(parseAmount("ten")).toBeNull());
});
''',
    },
    "bad_files": {
        "script.js": '''var x = 0
var data = []

function load() {
  var r = new XMLHttpRequest()
  r.open("GET", "http://localhost:3000/data", false)
  r.send()
  data = eval(r.responseText)
  for (var i = 0; i < data.length; i++) {
    document.body.innerHTML += "<div onclick='del(" + i + ")'>" + data[i].name + "</div>"
  }
}

function del(i) { data.splice(i, 1); location.reload() }

setInterval(load, 100)
''',
    },
}
