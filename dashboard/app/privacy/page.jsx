import { Contact } from "../legal";

export const dynamic = "force-dynamic";
export const metadata = { title: "Privacy policy" };

export default function Privacy() {
  return (
    <main className="legal">
      <h1>Privacy policy</h1>
      <p>Last updated 11 December 2026.</p>
      <p>Faceless Production House (&quot;the service&quot;) is a private, self-hosted video production tool run by its owner for the owner&apos;s own channels. It is not offered to the public. Only people the owner gives an account to can sign in.</p>

      <h2>What the service stores</h2>
      <ul>
        <li>Accounts: username, a hashed password and role.</li>
        <li>Sign-in records: a session cookie, and the IP address and browser of sign-in attempts, used for security.</li>
        <li>Content: videos and scripts you upload, their transcripts, the videos produced, review decisions and comments.</li>
        <li>Connected YouTube channels: an access token, the IDs and links of uploaded videos, their processing status, and statistics such as views, watch time, likes, comments, shares, subscribers gained and estimated revenue where available.</li>
      </ul>
      <p>The one cookie used keeps you signed in. There is no advertising or tracking.</p>

      <h2>YouTube API Services</h2>
      <p>The service uses YouTube API Services to upload videos to a channel its owner has connected and to read that channel&apos;s statistics. By connecting a channel you agree to the <a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a>. Google handles your data under the <a href="https://policies.google.com/privacy">Google Privacy Policy</a>. You can revoke access at any time at <a href="https://myaccount.google.com/permissions">Google account permissions</a>.</p>
      <p>Data received from Google is used only to publish and verify your videos and to show and improve their performance inside the service. It is not sold, not used for advertising and not shared with anyone, and its use follows the <a href="https://developers.google.com/terms/api-services-user-data-policy">Google API Services User Data Policy</a>, including the Limited Use requirements.</p>

      <h2>Who else receives data</h2>
      <ul>
        <li>YouTube (Google): the videos, titles, descriptions and thumbnails you approve.</li>
        <li>Telegram: review notifications to the owner, which can include the video, its title or its script.</li>
        <li>Anthropic (Claude): the transcript text and timings of an uploaded video, to plan the edit. No audio or video is sent. If the owner turns on AI script writing, topic facts are sent too.</li>
        <li>Wikipedia and RSS sources: search terms and article lookups, to verify facts.</li>
      </ul>

      <h2>Keeping and deleting data</h2>
      <p>Data stays on the owner&apos;s own servers while it is needed to run the service. Ask for your account, uploads or connected-channel data to be deleted and it is removed within 30 days. After access to a YouTube channel is revoked, its stored token and statistics are deleted within 30 days. Videos already on YouTube are managed on YouTube.</p>

      <h2>Contact</h2>
      <Contact />
    </main>
  );
}
