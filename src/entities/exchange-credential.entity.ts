import { EntityNameConst } from 'src/constant/entity-name';
import { ExchangeEnvironmentEnum } from 'src/constant/trading.enum';
import { Column, Entity, Index, JoinColumn, ManyToOne } from 'typeorm';
import { Admin } from './admin.entity';
import { AbstractTimeEntity } from './entity.interface';

@Entity(EntityNameConst.EXCHANGE_CREDENTIAL)
@Index(['userId', 'exchange', 'environment'])
export class ExchangeCredential extends AbstractTimeEntity {
  @Column({ name: 'user_id', type: 'int' })
  userId: number;

  @Column({ name: 'label', type: 'varchar', length: 80 })
  label: string;

  @Column({ name: 'exchange', type: 'varchar', length: 24, default: 'BINANCE' })
  exchange: string;

  @Column({
    name: 'environment',
    type: 'varchar',
    length: 24,
    default: ExchangeEnvironmentEnum.TESTNET,
  })
  environment: ExchangeEnvironmentEnum;

  @Column({ name: 'api_key_masked', type: 'varchar', length: 40 })
  apiKeyMasked: string;

  @Column({ name: 'api_key_encrypted', type: 'text' })
  apiKeyEncrypted: string;

  @Column({ name: 'api_secret_encrypted', type: 'text' })
  apiSecretEncrypted: string;

  @Column({ name: 'is_active', type: 'boolean', default: true })
  isActive: boolean;

  @Column({
    name: 'max_order_notional_usdt',
    type: 'numeric',
    precision: 28,
    scale: 8,
    default: '1000.00000000',
  })
  maxOrderNotionalUsdt: string;

  @Column({ name: 'kill_switch_enabled', type: 'boolean', default: false })
  killSwitchEnabled: boolean;

  @Column({ name: 'last_verified_at', type: 'timestamptz', nullable: true })
  lastVerifiedAt: Date | null;

  @ManyToOne(() => Admin, { onDelete: 'CASCADE' })
  @JoinColumn({ name: 'user_id' })
  user: Admin;
}
