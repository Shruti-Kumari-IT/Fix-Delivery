import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Logo } from "@/components/common";
import { useApi } from "@/lib/hooks";
import type { SystemInfo } from "@/lib/types";

const UPDATED = "13 December 2026";

function useContact() {
  const { data } = useApi<SystemInfo>("/api/system/info");
  return { name: data?.support?.name || "Fix Delivery", email: data?.support?.email || "" };
}

function Shell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="min-h-screen bg-background">
      <header className="border-b">
        <div className="mx-auto flex max-w-4xl items-center justify-between px-5 py-4">
          <Link to="/"><Logo /></Link>
          <Link to="/" className="flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="h-4 w-4" />Home</Link>
        </div>
      </header>
      <main className="mx-auto max-w-4xl px-5 py-10">
        <h1 className="font-display text-3xl font-bold">{title}</h1>
        <p className="mt-1 text-sm text-muted-foreground">Last updated: {UPDATED}</p>
        <div className="legal mt-8 space-y-6 text-[15px] leading-relaxed [&_h2]:mt-8 [&_h2]:font-display [&_h2]:text-xl [&_h2]:font-semibold [&_li]:ml-5 [&_li]:list-disc [&_ul]:space-y-1">
          {children}
        </div>
        <nav className="mt-12 flex flex-wrap gap-4 border-t pt-6 text-sm text-muted-foreground">
          <Link to="/privacy" className="hover:text-foreground">Privacy Policy</Link>
          <Link to="/terms" className="hover:text-foreground">Terms of Service</Link>
          <Link to="/refunds" className="hover:text-foreground">Refund &amp; Cancellation Policy</Link>
        </nav>
      </main>
    </div>
  );
}

function Contact() {
  const c = useContact();
  return c.email ? <a className="text-primary hover:underline" href={`mailto:${c.email}`}>{c.email}</a> : <span>the support chat on this website</span>;
}

export function Privacy() {
  const c = useContact();
  return (
    <Shell title="Privacy Policy">
      <p>This policy explains what {c.name} ("we") collects when you use this website and service, why, how long we keep it, and the rights you have, including under India's Digital Personal Data Protection Act, 2023.</p>

      <h2>1. What we collect</h2>
      <ul>
        <li><b>Account details:</b> name, email address, company (optional), password (stored only as a salted hash), and your Google name, email and profile picture if you sign in with Google.</li>
        <li><b>Contact details for alerts (optional):</b> mobile number and, if you turn on WhatsApp alerts, the CallMeBot key you enter.</li>
        <li><b>Your code and bug reports:</b> source files you upload or import from GitHub, error logs, screenshots and tests you attach.</li>
        <li><b>Billing records:</b> invoices, amounts, GST details you provide and payment references. Card, UPI and bank details are handled by our payment provider (Razorpay); we never see or store them.</li>
        <li><b>Technical data:</b> sign-in times, IP address in server logs, and a sign-in token kept in your browser so you stay signed in.</li>
      </ul>

      <h2>2. Why we use it</h2>
      <ul>
        <li>To create and secure your account, and to send sign-in, verification and service emails.</li>
        <li>To find, reproduce, fix and verify bugs in your code, and to deliver the fix to you.</li>
        <li>To bill you, keep the tax records the law requires, and handle refunds.</li>
        <li>To answer support messages and send the alerts you turned on.</li>
      </ul>
      <p>We do not sell your data, use your code to train AI models, or show you advertising.</p>

      <h2>3. How your code is protected</h2>
      <ul>
        <li>Uploaded code is encrypted at rest with a key unique to each project.</li>
        <li>Your code runs only inside an isolated, temporary "Error Twin" with no network access, resource limits and synthetic test settings. Real secrets (.env files, keys) are excluded on upload.</li>
        <li>Nothing is changed in your real systems. Every fix waits for your approval.</li>
      </ul>

      <h2>4. How long we keep it</h2>
      <ul>
        <li><b>Code:</b> as long as you choose on the project page (Data retention): until you delete it, after delivery, 24 hours or 7 days. When it is deleted, the encrypted files are shredded, the project key is destroyed and you receive a signed deletion certificate.</li>
        <li><b>Account data:</b> while your account is open. You can ask us to delete your account at any time.</li>
        <li><b>Invoices and payment records:</b> for the period required by Indian tax law (generally 8 years), even after your account is closed.</li>
      </ul>

      <h2>5. Who we share it with</h2>
      <p>Only with service providers that help us run the service, under their own security and privacy terms: our hosting and database providers, our email provider, Razorpay (payments), Google (only if you use Google sign-in) and CallMeBot (only if you turn on WhatsApp alerts). If an AI repair engine is enabled for your job, the relevant part of your code and error log is sent to that AI provider for that job only. We may disclose data if the law requires it.</p>

      <h2>6. Your rights</h2>
      <p>You can ask to access, correct, update or erase your personal data, withdraw consent (for example to alerts), nominate someone to exercise your rights, and raise a grievance. Most of this you can do yourself in Settings and on each project page. For anything else, contact our Grievance Officer at <Contact />; we reply within 7 days. If you are not satisfied, you may complain to the Data Protection Board of India.</p>

      <h2>7. Cookies and browser storage</h2>
      <p>We do not use advertising or tracking cookies. Your browser stores a sign-in token (for this session, or for 12 hours if you tick "Keep me signed in") and your language and theme choice.</p>

      <h2>8. Children</h2>
      <p>The service is for people aged 18 or over. We do not knowingly collect data from children.</p>

      <h2>9. Security incidents</h2>
      <p>If a breach affects your personal data, we will tell you and the Data Protection Board as the law requires, and explain what happened and what we are doing about it.</p>

      <h2>10. Changes</h2>
      <p>If we change this policy, we will update the date above and, for important changes, tell you by email or in the app.</p>

      <h2>11. Contact</h2>
      <p>{c.name} · <Contact /></p>
    </Shell>
  );
}

export function Terms() {
  const c = useContact();
  return (
    <Shell title="Terms of Service">
      <p>These terms are an agreement between you and {c.name} ("we") for the use of this website and bug-finding and bug-fixing service. By creating an account you accept them.</p>

      <h2>1. The service</h2>
      <p>We scan code you provide for bugs and security problems, reproduce reported bugs in an isolated test copy, propose fixes, and verify them with tests. A fix is delivered only when the failing test passes and your existing tests still pass, and only after you approve it. Some bugs cannot be fixed automatically; we then report what we found instead.</p>

      <h2>2. Your account</h2>
      <ul>
        <li>You must be 18 or older and give accurate information.</li>
        <li>Keep your password safe. You are responsible for activity on your account.</li>
        <li>Tell us at once if you think your account has been misused.</li>
      </ul>

      <h2>3. Your code and your responsibilities</h2>
      <ul>
        <li>Only upload code you own or are allowed to share with us for this purpose.</li>
        <li>Do not upload malware, code meant to attack our systems or other people, or personal data you are not allowed to share.</li>
        <li>You keep all rights in your code and in the fixes we deliver for it. You give us permission to store, run and change your code only to provide the service.</li>
        <li>Review every fix before using it. You decide whether and how to deploy it.</li>
      </ul>

      <h2>4. Prices, payment and taxes</h2>
      <ul>
        <li>Prices are shown on the Pricing page and on each issue before you submit it. Applicable taxes (such as GST) are added as shown on the invoice.</li>
        <li>You are charged for a repair only when you approve a verified fix, unless a plan or prepaid credit says otherwise.</li>
        <li>Payments are processed by Razorpay. Refunds follow our Refund &amp; Cancellation Policy.</li>
      </ul>

      <h2>5. Acceptable use</h2>
      <p>You must not try to break out of the test environment, overload the service, reverse-engineer it to copy it, resell it without permission, or use it for anything illegal. We may suspend accounts that do.</p>

      <h2>6. No guarantee and limits of liability</h2>
      <p>We work carefully and verify every delivered fix with tests, but software can have problems that tests do not show. The service is provided "as is". To the extent the law allows, we are not liable for indirect or consequential losses (such as lost profits or data), and our total liability for any claim is limited to the amount you paid us for the job concerned in the 3 months before the claim.</p>

      <h2>7. Confidentiality</h2>
      <p>We treat your code, error logs and bug reports as confidential and use them only to provide the service, as described in our Privacy Policy.</p>

      <h2>8. Ending the agreement</h2>
      <p>You can stop using the service and delete your projects at any time. We may suspend or close an account that breaks these terms, after warning you where reasonable. Sections 3, 6 and 9 continue after the agreement ends.</p>

      <h2>9. Law and disputes</h2>
      <p>These terms are governed by the laws of India. We will first try to resolve any dispute with you directly; contact <Contact />.</p>

      <h2>10. Changes</h2>
      <p>We may update these terms. We will tell you about important changes before they apply; continuing to use the service means you accept them.</p>
    </Shell>
  );
}

export function Refunds() {
  return (
    <Shell title="Refund & Cancellation Policy">
      <h2>1. Repairs</h2>
      <ul>
        <li>You pay for a repair only after you approve a verified fix. If we cannot reproduce or fix the bug, or you reject the fix, you are not charged for that repair.</li>
        <li>You can reject a fix at any time before approving it, at no charge.</li>
        <li>If we deliver later than the time promised for your plan (Express, Standard or Planned), the late-delivery discount shown on your invoice is applied automatically.</li>
      </ul>

      <h2>2. Refunds after payment</h2>
      <ul>
        <li>If an approved fix turns out not to fix the reported bug, tell us within 7 days of payment with the job number. We will fix it again at no cost or refund the amount paid for that job.</li>
        <li>If you were charged twice or charged by mistake, we refund the extra amount in full.</li>
        <li>Approved refunds are sent to the original payment method within 5–7 working days. Your bank may take a few more days to show it.</li>
      </ul>

      <h2>3. Subscriptions and prepaid credit</h2>
      <p>You can cancel a subscription at any time; it stays active until the end of the period already paid. Unused prepaid credit is refundable on request within 30 days of purchase if it has not been used.</p>

      <h2>4. How to ask</h2>
      <p>Write to <Contact /> or use the support chat, with your invoice number. We reply within 2 working days.</p>
    </Shell>
  );
}
