import { defineConfig } from "orval";

export default defineConfig({
  howdybox: {
    input: {
      target: "http://localhost:8000/openapi.json",
    },
    output: {
      mode: "tags-split",
      target: "./src/api/generated",
      schemas: "./src/api/generated/models",
      namingConvention: "PascalCase",
      client: "fetch",
      baseUrl: "",
      override: {
        mutator: {
          path: "./src/api/client.ts",
          name: "apiFetch",
        },
      },
    },
  },
});
