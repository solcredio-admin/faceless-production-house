import Link from "next/link";
import { Contact } from "../legal";

export const dynamic = "force-dynamic";
export const metadata = { title: "Terms of service" };

export default function Terms() {
  return (
    <main className="legal">
      <h1>Terms of service</h1>
      <p>Last updated 11 December 2026.</p>
      <p>Faceless Production House (&quot;the service&quot;) is a private video production tool. By signing in or connecting a channel you agree to these terms and to the <Link href="/privacy">privacy policy</Link>.</p>

      <h2>Access</h2>
      <p>Accounts are given by the owner and are personal. Keep your password private. Access can be removed at any time.</p>

      <h2>Your content</h2>
      <p>You keep your rights in what you upload. Upload only material you own or are allowed to use. You give the service permission to store, edit and publish it as needed to produce the videos you ask for.</p>
      <p>Videos can use AI voices, AI-assisted editing, generated 3D visuals and public sources. Review each video before approving it. You are responsible for what is published, including its accuracy and any disclosures a platform requires.</p>

      <h2>Platforms</h2>
      <p>Publishing to YouTube is subject to the <a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a> and YouTube&apos;s community and monetization policies. Other platforms have their own terms.</p>

      <h2>Acceptable use</h2>
      <p>Do not use the service for unlawful, deceptive, hateful or infringing content, to impersonate anyone, or to get around a platform&apos;s rules or limits.</p>

      <h2>No warranty</h2>
      <p>The service is provided as it is, with no guarantee that it will be available, free of errors, or that videos will perform or earn anything. To the extent the law allows, the owner is not liable for indirect or consequential loss arising from its use.</p>

      <h2>Changes and contact</h2>
      <p>These terms can change; the date above shows the current version.</p>
      <Contact />
    </main>
  );
}
