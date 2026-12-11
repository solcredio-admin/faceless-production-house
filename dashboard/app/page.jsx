import Office from "./office/Office";

export const metadata = { title: "Worker town" };

export default function Home() {
  return (
    <main className="hero">
      <h1 className="sr-only">Worker town</h1>
      <Office />
    </main>
  );
}
