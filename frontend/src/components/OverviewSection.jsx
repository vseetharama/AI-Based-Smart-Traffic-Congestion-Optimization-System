import AnimatedHeading from "./AnimatedHeading";
import { Check } from "lucide-react";

const objectives = [
  "Measure vehicle activity across the four monitored roads.",
  "Adjust signal timing using the traffic conditions reported by the system.",
  "Make current and historical traffic information available for review.",
];

export default function OverviewSection() {
  return (
    <section className="mt-8 lg:mt-10">
      <div className="rounded-2xl border border-[#DCE5DF] bg-white px-5 py-6 shadow-sm sm:px-8">
        <div>
          <AnimatedHeading as="h2" animateOnView={false} className="page-heading text-2xl font-semibold">
            About the Project
          </AnimatedHeading>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-[#61756A] sm:text-base">
            A traffic-management application that analyzes road video and presents signal and traffic information through a live dashboard and historical analytics.
          </p>

          <h3 className="mt-5 text-sm font-semibold text-[#173B2E]">Project objectives</h3>
          <ul className="mt-3 grid list-unstyled grid-cols-1 gap-3 p-0 md:grid-cols-3">
            {objectives.map((objective) => (
              <li key={objective} className="flex items-start gap-2 text-sm leading-6 text-[#61756A]">
                <Check className="mt-1 h-4 w-4 shrink-0 text-[#27845A]" aria-hidden="true" />
                <span>{objective}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
