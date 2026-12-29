interface HeroBannerProps {
  greetingName: string;
  subtitleLine: string;
}

export function HeroBanner({ greetingName, subtitleLine }: HeroBannerProps) {
  return (
    <section className="relative flex items-center justify-between gap-2 overflow-hidden rounded-card bg-mm-hero px-4 py-5 text-white sm:gap-4 sm:px-7 md:px-10">
      <div className="relative z-10 min-w-0 flex-1 space-y-3">
        <span className="inline-block text-sm font-medium text-mm-lime">
          С возвращением, {greetingName}!
        </span>
        <h2 className="text-lg font-bold leading-tight text-white sm:font-h1 sm:text-h1">
          Питание на сегодня
        </h2>
        <p className="max-w-xl font-body-md text-body-md text-white/95">{subtitleLine}</p>
      </div>
      <div className="relative z-10 flex shrink-0 items-center justify-end">
        <img
          src="/meal-mentor-mascot.png"
          alt="Meal Mentor — маскот приложения"
          className="h-auto w-[22vw] sm:w-auto object-contain drop-shadow-xl sm:h-24 md:h-28"
          width={168}
          height={168}
          loading="lazy"
          decoding="async"
        />
      </div>
    </section>
  );
}
