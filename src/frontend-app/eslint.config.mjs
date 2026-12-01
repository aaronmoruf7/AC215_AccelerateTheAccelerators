// Flat config for the front end. There is no build step and no node_modules
// here: CI runs ESLint through `npx`, and this file is the whole setup.
//
// The rule set is deliberately small. These are the mistakes that actually
// ship in a file with no compiler watching it -- a name that does not exist, a
// variable assigned and never read, a `case` that falls into the next one.
// Style is not policed; the file is consistent and arguing about it in review
// is not worth a toolchain.
export default [
  {
    files: ["*.js"],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "script",
      globals: {
        window: "readonly", document: "readonly", location: "readonly",
        history: "readonly", fetch: "readonly", console: "readonly",
        setTimeout: "readonly", clearTimeout: "readonly",
        setInterval: "readonly", clearInterval: "readonly",
        navigator: "readonly", localStorage: "readonly",
        AbortController: "readonly", URLSearchParams: "readonly",
        sessionStorage: "readonly", crypto: "readonly", URL: "readonly",
        requestAnimationFrame: "readonly", Event: "readonly",
      },
    },
    linterOptions: { reportUnusedDisableDirectives: true },
    rules: {
      "no-undef": "error",
      // `_` is the conventional name for a value we are deliberately ignoring.
      "no-unused-vars": ["error", { args: "none", varsIgnorePattern: "^_$",
                                    caughtErrors: "none" }],
      "no-redeclare": "error",
      "no-dupe-keys": "error",
      "no-dupe-args": "error",
      "no-duplicate-case": "error",
      "no-fallthrough": "error",
      "no-unreachable": "error",
      "no-cond-assign": "error",
      "no-constant-condition": ["error", { checkLoops: false }],
      "no-self-compare": "error",
      "no-unsafe-negation": "error",
      "use-isnan": "error",
      "valid-typeof": "error",
    },
  },
];
