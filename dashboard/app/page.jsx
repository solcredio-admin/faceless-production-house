import Office from "./office/Office";

export const metadata = { title: "Production workflow" };

export default function Home() {
  return (
    <main className="hero">
      <h1 className="sr-only">Production automation workflow</h1>
      <Office />
    </main>
  );
}
