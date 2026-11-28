import Office from "./office/Office";

export const metadata = { title: "The house" };

// Landing: the worker house is the whole hero.
export default function Home() {
  return (
    <main className="hero">
      <h1 className="sr-only">The house: every production bot at work</h1>
      <Office />
    </main>
  );
}
