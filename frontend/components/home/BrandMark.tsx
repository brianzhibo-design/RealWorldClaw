import Image from "next/image";

interface BrandMarkProps {
  className?: string;
  alt?: string;
  priority?: boolean;
}

export function BrandMark({ className = "h-[24px] w-[24px]", alt = "", priority = false }: BrandMarkProps) {
  return (
    <span
      className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-[4px] border border-[#2a313b] bg-[#0e1114] ${className}`}
      aria-hidden={alt === "" ? true : undefined}
    >
      <Image
        src="/images/rwc/rwc-emblem.webp"
        alt={alt}
        width={48}
        height={48}
        priority={priority}
        unoptimized
        className="h-full w-full object-cover"
      />
    </span>
  );
}
