import { worker } from "../../lib/worker";
import Niches from "./Niches";

export const dynamic = "force-dynamic";
export const metadata = { title: "Niches" };

export default async function NichesPage() {
  const data = await worker("/niches");
  return (
    <main>
      <header className="masthead small">
        <h1>Niches</h1>
        <p className="lede">Pausing a niche stops new productions for it. Videos already waiting for review stay there.</p>
      </header>
      <Niches niches={data.niches} styles={data.styles} />
    </main>
  );
}
