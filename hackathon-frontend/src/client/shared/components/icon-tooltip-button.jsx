import { Children, cloneElement, forwardRef, isValidElement } from 'react';
import { Button } from '@/shared/components/ui/button';
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/shared/components/ui/tooltip';
import { cn } from '@/shared/lib/utils';

/**
 * Icon-only button with a tooltip. The label is exposed via aria-label and the tooltip.
 * With `asChild`, `children` must be a single element (e.g. `<a>` or `<Link>`); its content is
 * replaced by the icon and it receives the button styling.
 */
const IconTooltipButton = forwardRef(function IconTooltipButton(
    {
        label,
        icon: Icon,
        asChild = false,
        children,
        tooltipSide = 'bottom',
        className,
        variant = 'outline',
        size = 'icon',
        ...buttonProps
    },
    ref
) {
    const icon = Icon ? <Icon className="size-4" aria-hidden="true" /> : null;
    const child = asChild ? Children.only(children) : null;

    return (
        <TooltipProvider delayDuration={200}>
            <Tooltip>
                <TooltipTrigger asChild>
                    <Button
                        ref={ref}
                        asChild={asChild}
                        variant={variant}
                        size={size}
                        className={cn('size-8 shrink-0', className)}
                        aria-label={label}
                        {...buttonProps}
                    >
                        {asChild && isValidElement(child) ? cloneElement(child, undefined, icon) : icon}
                    </Button>
                </TooltipTrigger>
                <TooltipContent side={tooltipSide}>{label}</TooltipContent>
            </Tooltip>
        </TooltipProvider>
    );
});

export default IconTooltipButton;
export { IconTooltipButton };
