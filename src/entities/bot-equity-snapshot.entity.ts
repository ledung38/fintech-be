import { EntityNameConst } from 'src/constant/entity-name';
import { ExecutionModeEnum } from 'src/constant/trading.enum';
import { Column, Entity, Index, JoinColumn, ManyToOne } from 'typeorm';
import { BotConfig } from './bot-config.entity';
import { AbstractTimeEntity } from './entity.interface';

@Entity(EntityNameConst.BOT_EQUITY_SNAPSHOT)
@Index(['botId', 'snapshotTime'])
@Index(['userId', 'snapshotTime'])
export class BotEquitySnapshot extends AbstractTimeEntity {
  @Column({ name: 'bot_id', type: 'int' })
  botId: number;

  @Column({ name: 'user_id', type: 'int' })
  userId: number;

  @Column({
    name: 'execution_mode',
    type: 'varchar',
    length: 24,
    default: ExecutionModeEnum.PAPER,
  })
  executionMode: ExecutionModeEnum;

  @Column({ name: 'snapshot_time', type: 'bigint' })
  snapshotTime: string;

  @Column({
    name: 'initial_capital_usdt',
    type: 'numeric',
    precision: 28,
    scale: 8,
  })
  initialCapitalUsdt: string;

  @Column({
    name: 'equity_usdt',
    type: 'numeric',
    precision: 28,
    scale: 8,
  })
  equityUsdt: string;

  @Column({
    name: 'realized_pnl',
    type: 'numeric',
    precision: 28,
    scale: 8,
    default: '0.00000000',
  })
  realizedPnl: string;

  @Column({
    name: 'unrealized_pnl',
    type: 'numeric',
    precision: 28,
    scale: 8,
    default: '0.00000000',
  })
  unrealizedPnl: string;

  @Column({
    name: 'total_pnl',
    type: 'numeric',
    precision: 28,
    scale: 8,
    default: '0.00000000',
  })
  totalPnl: string;

  @Column({
    name: 'roi_pct',
    type: 'numeric',
    precision: 18,
    scale: 6,
    default: '0.000000',
  })
  roiPct: string;

  @Column({
    name: 'trigger_source',
    type: 'varchar',
    length: 24,
    default: 'CRON',
  })
  triggerSource: string;

  @ManyToOne(() => BotConfig, { onDelete: 'CASCADE' })
  @JoinColumn({ name: 'bot_id' })
  bot: BotConfig;
}
