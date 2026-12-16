import { ApiPropertyOptional } from '@nestjs/swagger';
import { IsEnum, IsOptional, IsString, Matches } from 'class-validator';
import { MarketModeEnum } from 'src/constant/trading.enum';

export class GetUniverseDto {
  @ApiPropertyOptional({
    description: 'Tên rổ Universe (ALL, TOP10, TOP20, TOP30, TOP50, TOP100)',
    default: 'TOP30',
    example: 'TOP30',
  })
  @IsOptional()
  @IsString()
  name?: string = 'TOP30';

  @ApiPropertyOptional({
    enum: MarketModeEnum,
    default: MarketModeEnum.SPOT,
    description: 'Chế độ thị trường (SPOT hoặc FUTURES)',
  })
  @IsOptional()
  @IsEnum(MarketModeEnum)
  marketMode?: MarketModeEnum = MarketModeEnum.SPOT;

  @ApiPropertyOptional({
    description: 'Ngày snapshot cụ thể theo UTC (YYYY-MM-DD). Bỏ trống để lấy mới nhất.',
    example: '2026-12-04',
  })
  @IsOptional()
  @Matches(/^\d{4}-\d{2}-\d{2}$/, {
    message: 'date phải đúng định dạng YYYY-MM-DD',
  })
  date?: string;
}
