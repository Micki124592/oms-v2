# OMS saved views: use the same unread predicate as Chatwoot's own unread sort.
# The query flag is stored beside the normal payload; inbox and permission filters
# still run through the stock FilterService. No message/read state is duplicated.
module OmsUnreadSavedViews
  def base_relation
    relation = super
    return relation unless @params[:oms_unread_only] == true || @params[:oms_unread_only] == 'true'

    relation.where(Conversation.unread_messages_count_arel.gt(0))
  end
end

Rails.application.config.to_prepare do
  Conversations::FilterService.prepend(OmsUnreadSavedViews) unless Conversations::FilterService < OmsUnreadSavedViews
end
