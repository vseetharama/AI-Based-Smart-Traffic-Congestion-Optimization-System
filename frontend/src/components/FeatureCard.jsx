import { motion, useReducedMotion } from "framer-motion";
import { ArrowRight } from "lucide-react";

export default function FeatureCard({ icon, title, description, accent, onLearnMore }) {
  const prefersReducedMotion = useReducedMotion();
  const Icon =
    typeof icon === "function" ||
    (icon &&
      typeof icon === "object" &&
      (icon.$$typeof === Symbol.for("react.forward_ref") ||
        icon.$$typeof === Symbol.for("react.memo") ||
        icon.$$typeof === Symbol.for("react.lazy")))
      ? icon
      : null;

  return (
    <motion.div
      className="group relative h-full overflow-hidden rounded-2xl border border-[#DCE5DF] bg-white p-5 shadow-sm transition duration-200 hover:border-[#27845A]"
      whileHover={prefersReducedMotion ? undefined : { y: -2 }}
      transition={{ duration: 0.25 }}
    >
      <div className={`inline-flex rounded-xl ${accent} p-3`}>
        {Icon ? <Icon className="h-6 w-6 text-[#27845A]" /> : icon}
      </div>

      <h3 className="mt-4 text-lg font-semibold text-[#173B2E]">{title}</h3>
      <p className="mt-2 text-sm leading-6 text-[#61756A]">{description}</p>

      <motion.button
        type="button"
        onClick={onLearnMore}
        whileHover={prefersReducedMotion ? undefined : { scale: 1.02 }}
        whileTap={prefersReducedMotion ? undefined : { scale: 0.98 }}
        className="secondary-action mt-4 px-3 py-2 text-sm"
      >
        <span>Learn more</span>
        <motion.span className="ml-2 inline-flex" whileHover={prefersReducedMotion ? undefined : { x: 4 }} transition={{ duration: 0.2 }}>
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </motion.span>
      </motion.button>
    </motion.div>
  );
}
