export default function WorkflowStep({ stepNumber, icon: Icon, title, description, accent }) {
  return (
    <div className="group h-full rounded-2xl border border-[#DCE5DF] bg-white p-4 shadow-sm transition duration-200 hover:border-[#27845A]">
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 items-center justify-center rounded-full border border-[#D6E8DC] bg-[#E8F2EC] text-sm font-semibold text-[#173B2E]">
          {stepNumber}
        </div>
        <div className={`inline-flex rounded-xl ${accent} p-2.5`}>
          <Icon className="h-5 w-5 text-[#27845A]" strokeWidth={2.2} />
        </div>
      </div>

      <h3 className="mt-3 text-base font-semibold text-[#173B2E]">{title}</h3>
      <p className="mt-2 text-sm leading-6 text-[#61756A]">{description}</p>
    </div>
  );
}
