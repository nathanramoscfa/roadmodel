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
];

export default config;
