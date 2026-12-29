import { DISCLAIMER_PARAGRAPHS } from "./disclaimerText";

interface DisclaimerTextBlockProps {
  className?: string;
}

export function DisclaimerTextBlock({ className = "" }: DisclaimerTextBlockProps) {
  return (
    <section className={`${className}`}>
      <div className="space-y-4 text-base leading-7">
        {DISCLAIMER_PARAGRAPHS.map((paragraph) => (
          <p key={paragraph}>{paragraph}</p>
        ))}
      </div>
    </section>
  );
}
