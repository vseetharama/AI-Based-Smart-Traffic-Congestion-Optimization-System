import { motion, useReducedMotion } from "framer-motion";

export default function AnimatedHeading({
  as = "h2",
  children,
  className = "",
  underline = true,
  hero = false,
  animateOnView = true,
}) {
  const prefersReducedMotion = useReducedMotion();
  const Component = motion[as];
  const shouldAnimate = animateOnView && !prefersReducedMotion;

  const baseClassName = `${hero ? "relative inline-block" : "relative inline-block"} ${className}`;

  return (
    <div className="flex flex-col items-center text-center">
      <Component
        className={baseClassName}
        initial={!shouldAnimate ? false : hero ? { opacity: 0, y: 18, scale: 0.95, filter: "blur(10px)" } : { opacity: 0, y: 18, filter: "blur(8px)" }}
        animate={hero && shouldAnimate ? { opacity: 1, y: 0, scale: 1, filter: "blur(0px)" } : undefined}
        whileInView={hero || !shouldAnimate ? undefined : { opacity: 1, y: 0, filter: "blur(0px)" }}
        viewport={{ once: true, amount: 0.2 }}
        transition={{ duration: 0.7, ease: "easeOut" }}
        style={{ textShadow: "none" }}
      >
        {children}
      </Component>
      {underline && (
        <motion.span
          className="mt-3 block h-[2px] w-24 rounded-full bg-[#27845A]"
            initial={!shouldAnimate ? false : { scaleX: 0, opacity: 0 }}
            animate={hero && shouldAnimate ? { scaleX: 1, opacity: 1 } : undefined}
            whileInView={hero || !shouldAnimate ? undefined : { scaleX: 1, opacity: 1 }}
          viewport={{ once: true, amount: 0.2 }}
          transition={{ duration: 0.55, ease: "easeOut" }}
          style={{ transformOrigin: "center" }}
        />
      )}
    </div>
  );
}
