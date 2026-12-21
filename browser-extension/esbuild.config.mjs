import esbuild from "esbuild";

await esbuild.build({
  entryPoints: {
    background: "src/background.ts",
    content: "src/content.ts",
    popup: "src/popup.ts",
  },
  bundle: true,
  outdir: "dist",
  format: "esm",
  target: "es2022",
  platform: "browser",
  sourcemap: false,
  minify: true,
});
