// web/eslint.config.mjs
//
// Next 16 removed `next lint`, so `npm run lint` calls ESLint itself, with the
// same two rule sets .eslintrc.json extended.
import coreWebVitals from "eslint-config-next/core-web-vitals";
import typescript from "eslint-config-next/typescript";

const config = [
  { ignores: [".next/**", "node_modules/**", "next-env.d.ts", "playwright-report/**", "test-results/**"] },
  ...coreWebVitals,
  ...typescript,
  {
    // React Compiler rules, new with Next 16's preset. The site does not use
    // the compiler and this code predates them, so they warn until it is
    // rewritten; every rule Next 15's preset enforced still fails the build.
    rules: {
      "react-hooks/immutability": "warn",
      "react-hooks/refs": "warn",
      "react-hooks/set-state-in-effect": "warn",
    },
  },
];

export default config;
